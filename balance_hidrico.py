"""Balance hídrico del suelo FAO-56 (Allen et al., 1998) con paso horario.

Modelo físico del gemelo digital:
- coeficiente de cultivo dual Kc = Ks·Kcb + Ke (cap. 7), con la curva de Kcb por etapas (ec. 66)
  y su ajuste climático (ec. 70);
- evaporación del suelo con capa superficial (TEW/REW, ec. 71–77) y fracción mojada del goteo fw;
- estrés hídrico Ks (ec. 84) con p ajustada a la ETc (tabla 22);
- agotamiento de la zona radicular Dr (ec. 85). Como extensión subdiaria, el agua por encima de
  capacidad de campo no drena al instante sino con constante de tiempo τ (drenaje exponencial).

La humedad simulada se expresa en la misma escala que la sonda de campo con una relación lineal
entre PWP y FC (y entre FC y saturación por encima), para compararla con la medida real.

Asimilación de la sonda («kalman»): filtro de Kalman escalar sobre el agua del suelo x (mm). Cada hora
la varianza del estado crece con el ruido del modelo (más con más consumo, riego o lluvia) y, con una
lectura, el estado se corrige x += K·(z − x) con K = P/(P + R), donde R es el error de la sonda llevado
a milímetros con la pendiente de la escala. Da el estado más probable y su incertidumbre (±2σ).
"""
from datetime import date, datetime
import math

# Kcb por etapa (ini, med, fin), duración de etapas en días (ini, des, med, fin), altura h (m),
# profundidad radicular Zr (m) y fracción de agotamiento p. Basado en FAO-56, tablas 11, 17 y 22.
# Ks por debajo del cual se habla de estrés hídrico: un 5 % menos de transpiración. Con Ks < 1 a secas,
# la hora en que el programa decide regar (el suelo acaba de cruzar el umbral) ya contaría como estrés.
KS_ESTRES = 0.95

CULTIVOS = {
    "tomate":    {"nombre": "Tomate",              "kcb": (0.15, 1.10, 0.70), "etapas": (30, 40, 45, 30), "h": 0.6, "zr": 0.7, "p": 0.40},
    "calabacin": {"nombre": "Calabacín",           "kcb": (0.15, 0.90, 0.70), "etapas": (25, 35, 25, 15), "h": 0.3, "zr": 0.6, "p": 0.50},
    "arandano":  {"nombre": "Arándano (arbusto)",  "kcb": (0.20, 1.00, 0.40), "etapas": (20, 50, 75, 60), "h": 1.5, "zr": 0.6, "p": 0.50},
    "fresa":     {"nombre": "Fresa",               "kcb": (0.15, 0.80, 0.70), "etapas": (20, 30, 60, 30), "h": 0.2, "zr": 0.3, "p": 0.20},
    "hortaliza": {"nombre": "Hortaliza",           "kcb": (0.15, 0.95, 0.85), "etapas": (25, 35, 40, 20), "h": 0.3, "zr": 0.5, "p": 0.40},
    "cereal":    {"nombre": "Cereal",              "kcb": (0.15, 1.10, 0.25), "etapas": (20, 25, 60, 30), "h": 1.0, "zr": 1.2, "p": 0.55},
    "frutal":    {"nombre": "Frutal",              "kcb": (0.35, 0.90, 0.65), "etapas": (20, 70, 90, 30), "h": 4.0, "zr": 1.2, "p": 0.50},
    "vinedo":    {"nombre": "Viñedo",              "kcb": (0.15, 0.65, 0.40), "etapas": (30, 60, 40, 80), "h": 1.5, "zr": 1.0, "p": 0.45},
    "barbecho":  {"nombre": "Barbecho",            "kcb": (0.15, 0.15, 0.15), "etapas": (30, 30, 30, 30), "h": 0.0, "zr": 0.3, "p": 0.50},
}

# θFC y θWP (m³/m³) y REW (mm): valores centrales de FAO-56, tabla 19. «sustrato» para macetas.
SUELOS = {
    "arenoso":          {"nombre": "Arenoso",          "fc": 0.12, "wp": 0.045, "rew": 5},
    "franco_arenoso":   {"nombre": "Franco arenoso",   "fc": 0.23, "wp": 0.11,  "rew": 8},
    "franco":           {"nombre": "Franco",           "fc": 0.25, "wp": 0.12,  "rew": 9},
    "franco_limoso":    {"nombre": "Franco limoso",    "fc": 0.29, "wp": 0.15,  "rew": 9.5},
    "franco_arcilloso": {"nombre": "Franco arcilloso", "fc": 0.32, "wp": 0.20,  "rew": 10},
    "arcilloso":        {"nombre": "Arcilloso",        "fc": 0.36, "wp": 0.22,  "rew": 10},
    "sustrato":         {"nombre": "Sustrato de maceta", "fc": 0.40, "wp": 0.12, "rew": 6},
}

KC_MIN = 0.15
ZE = 0.10  # profundidad de la capa de evaporación (m)
SINCRONIZACION = ("nunca", "tras_huecos", "diaria", "kalman")
# Error típico de la sonda (1σ) como fracción del tramo PWP–FC de su escala: un 3 % del agua útil.
ERROR_SONDA_FRAC = 0.03


def ruido_proceso(etc, riego, lluvia):
    """Varianza (mm²) que gana el estado del modelo en una hora: errores de ETc, del riego y de la lluvia."""
    return (0.1 + 0.25 * etc + 0.1 * (riego + lluvia)) ** 2


def kcb_etapa(cultivo, dias):
    """Curva de Kcb por etapas (FAO-56 ec. 66): constante en inicial y media, lineal en desarrollo y final."""
    c = CULTIVOS[cultivo]
    ini, med, fin = c["kcb"]
    li, ld, lm, lf = c["etapas"]
    if dias <= li:
        return ini
    if dias <= li + ld:
        return ini + (dias - li) / ld * (med - ini)
    if dias <= li + ld + lm:
        return med
    if dias <= li + ld + lm + lf:
        return med + (dias - li - ld - lm) / lf * (fin - med)
    return fin


def ajuste_clima(u2, hr_min, h):
    """Corrección de Kcb medio y final por clima (FAO-56 ec. 70)."""
    u2 = min(6.0, max(1.0, u2))
    hr_min = min(80.0, max(20.0, hr_min))
    return (0.04 * (u2 - 2) - 0.004 * (hr_min - 45)) * (max(h, 0.0) / 3) ** 0.3


def ks(dr, taw, raw):
    """Coeficiente de estrés hídrico (FAO-56 ec. 84)."""
    if dr <= raw:
        return 1.0
    return max(0.0, (taw - dr) / max(1e-9, taw - raw))


def kr(de, tew, rew):
    """Reducción de la evaporación (FAO-56 ec. 74)."""
    if de <= rew:
        return 1.0
    return max(0.0, (tew - de) / max(1e-9, tew - rew))


def parametros(sector=None, **cambios):
    """Parámetros por defecto de un sector, sobrescritos por `cambios`."""
    sector = sector or {}
    cultivo = cambios.get("cultivo") or sector.get("cultivo") or "hortaliza"
    if cultivo not in CULTIVOS:
        raise ValueError(f"Cultivo no reconocido: {cultivo}")
    c = CULTIVOS[cultivo]
    maceta = sector.get("sustrato") == "maceta"
    p = {"cultivo": cultivo, "suelo": "sustrato" if maceta else "franco", "zr": 0.3 if maceta else c["zr"], "p": c["p"],
         "fw": 0.35, "factor_et0": 1.0, "lluvia": True, "tau_drenaje_h": 4.0, "area_m2": None,
         "inicio_cultivo": None, "sincronizacion": "tras_huecos", "hueco_h": 24,
         # Sonda: sesgo que se resta a cada lectura y, con «kalman», cada cuántas horas se asimila (1 o 24).
         "sesgo_sonda": 0.0, "asimilar_cada_h": 1}
    for clave, valor in cambios.items():
        if clave in p and valor is not None:
            p[clave] = valor
    if p["suelo"] not in SUELOS:
        raise ValueError(f"Suelo no reconocido: {p['suelo']}")
    if p["sincronizacion"] not in SINCRONIZACION:
        raise ValueError("Sincronización no válida")
    rangos = {"zr": (0.1, 3.0), "p": (0.1, 0.8), "fw": (0.05, 1.0), "factor_et0": (0.2, 1.5), "tau_drenaje_h": (0.5, 240.0), "hueco_h": (2, 24 * 30),
              "sesgo_sonda": (-30.0, 30.0), "asimilar_cada_h": (1, 24)}
    for clave, (lo, hi) in rangos.items():
        p[clave] = float(p[clave])
        if not lo <= p[clave] <= hi:
            raise ValueError(f"{clave} fuera de rango ({lo}–{hi})")
    if p["area_m2"] is not None:
        p["area_m2"] = float(p["area_m2"])
        if not 0.1 <= p["area_m2"] <= 1e6:
            raise ValueError("area_m2 fuera de rango")
    p["lluvia"] = bool(p["lluvia"])
    return p


class Escala:
    """Relación lineal entre el almacenamiento del suelo y la lectura de la sonda.

    x = agua respecto a capacidad de campo (mm): x = −Dr si está por debajo de FC, x > 0 por encima.
    """

    def __init__(self, escala, taw):
        self.pwp, self.fc, self.sp = float(escala["pwp"]), float(escala["fc"]), float(escala["sp"])
        if not self.pwp < self.fc < self.sp:
            raise ValueError("La escala de la sonda debe cumplir PWP < FC < SP")
        self.taw = taw
        self.xsat = taw * (self.sp - self.fc) / (self.fc - self.pwp)

    def sonda(self, x):
        if x >= 0:
            return self.fc + (self.sp - self.fc) * min(x, self.xsat) / self.xsat
        return self.fc + (self.fc - self.pwp) * max(x, -self.taw) / self.taw

    def agua(self, lectura):
        if lectura >= self.fc:
            return min(self.xsat, (lectura - self.fc) / (self.sp - self.fc) * self.xsat)
        return max(-self.taw, (lectura - self.fc) / (self.fc - self.pwp) * self.taw)

    def pendiente(self, x):
        """Puntos de la sonda por mm de agua en el estado x."""
        return (self.sp - self.fc) / self.xsat if x >= 0 else (self.fc - self.pwp) / self.taw


def escala_volumetrica(suelo):
    """Escala en contenido volumétrico (%) para fincas sin sonda: PWP, FC y saturación ≈ 0,45 (o FC+5 %)."""
    s = SUELOS[suelo]
    fc, wp = 100 * s["fc"], 100 * s["wp"]
    return {"pwp": wp, "madp": round(wp + 0.5 * (fc - wp), 1), "fc": fc, "sp": max(45.0, fc + 5), "estimada": False, "unidad": "% vol."}


def capacidad(p):
    s = SUELOS[p["suelo"]]
    taw = 1000 * (s["fc"] - s["wp"]) * p["zr"]
    tew = 1000 * (s["fc"] - 0.5 * s["wp"]) * ZE
    return taw, tew, min(s["rew"], tew - 0.1)


def eventos_riego(horas, riego_l, humedad, max_horas=12):
    """Bloques de horas seguidas con riego, con la lectura antes (≤3 h) y el máximo tras el riego (≤3 h)."""
    eventos, i, n = [], 0, len(horas)
    while i < n:
        if not riego_l[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and riego_l[j + 1] and j - i < max_horas:
            j += 1
        antes = next((humedad[k] for k in range(i, max(-1, i - 4), -1) if humedad[k] is not None), None)
        despues = [humedad[k] for k in range(j, min(n, j + 4)) if humedad[k] is not None]
        eventos.append({"i": i, "j": j, "litros": sum(riego_l[i:j + 1]), "antes": antes, "despues": max(despues) if despues else None})
        i = j + 1
    return eventos


def estimar_area(horas, riego_l, humedad, escala_sonda, p, hasta=None):
    """Área mojada equivalente (m²) que convierte litros en mm, identificada con la subida de la sonda
    en cada riego: A = L / Δx. Solo usa eventos anteriores a `hasta` (periodo de calibración)."""
    taw, _, _ = capacidad(p)
    escala = Escala(escala_sonda, taw)
    valores = []
    for e in eventos_riego(horas, riego_l, humedad):
        if hasta is not None and e["j"] >= hasta:
            break
        if e["antes"] is None or e["despues"] is None or e["litros"] <= 0:
            continue
        # Se descartan los riegos que llevan la sonda a saturación: su subida ya no mide el agua aplicada.
        if e["antes"] >= escala.fc or e["despues"] >= escala.sp:
            continue
        dx = escala.agua(e["despues"]) - escala.agua(e["antes"])
        if dx > 0.2:  # subida de más de 0,2 mm: por debajo domina el ruido de la sonda
            valores.append(e["litros"] / dx)
    if len(valores) < 3:
        return None, len(valores)
    valores.sort()
    return round(min(5000.0, max(0.5, valores[len(valores) // 2])), 2), len(valores)


def _clima_por_hora(horas, clima_horas, factor):
    """Alinea la serie de clima con la rejilla horaria del caso."""
    por_ts = {f["ts"][:13]: f for f in clima_horas}
    salida = []
    for t in horas:
        f = por_ts.get(t[:13])
        salida.append({"et0": (f.get("et0_mm") or 0.0) * factor if f else None, "lluvia": (f.get("lluvia_mm") or 0.0) if f else None,
                       "hr": f.get("hr_pct") if f else None, "u2": (f["viento_kmh"] / 3.6 * 0.748) if f and f.get("viento_kmh") is not None else None})
    return salida


def _diario(cl):
    """Por día: ET0, HR mínima y u2 medio, para p ajustada y la corrección climática de Kcb."""
    dias = {}
    for i, c in enumerate(cl):
        dias.setdefault(i // 24, []).append(c)
    salida = {}
    for d, v in dias.items():
        hr = [c["hr"] for c in v if c["hr"] is not None]
        u2 = [c["u2"] for c in v if c["u2"] is not None]
        salida[d] = {"et0": sum(c["et0"] or 0 for c in v), "hr_min": min(hr) if hr else 45.0, "u2": sum(u2) / len(u2) if u2 else 2.0}
    return salida


def simular(horas, clima_horas, riego_mm=None, humedad=None, escala_sonda=None, p=None, programa=None, estado=None):
    """Simula el balance hídrico hora a hora.

    horas: lista de marcas «YYYY-MM-DDTHH:MM»; clima_horas: salida de clima.historico/prevision.
    riego_mm: riego aplicado por hora (mm). Donde vale None (o si no se da), el riego lo decide `programa`:
      así el pasado puede llevar el riego medido por el caudalímetro y el futuro el programa propuesto.
    humedad: lectura de la sonda por hora (o None) para sincronizar y comparar (se le resta `sesgo_sonda`).
    programa: {"mm_h": lámina horaria del emisor (o una por hora), "ventana": (h_ini, h_fin), "umbral": fracción de RAW}.
    estado: {"x": agua del suelo respecto a FC (mm), "de": agotamiento de la capa de evaporación (mm)} al empezar, para
      continuar una simulación anterior (predicción a 24 h desde el estado estimado). Sin él, se arranca de la primera
      lectura o de capacidad de campo.

    Con `sincronizacion="kalman"`, cada paso con lectura asimilada lleva su innovación: `nu` (lectura menos estado
    previsto, en puntos de la sonda) y `nis` (innovación al cuadrado entre su varianza esperada, P⁻ + R).
    """
    p = p or parametros()
    c = CULTIVOS[p["cultivo"]]
    taw, tew, rew = capacidad(p)
    escala = Escala(escala_sonda or escala_volumetrica(p["suelo"]), taw)
    n = len(horas)
    humedad = humedad or [None] * n
    if p.get("sesgo_sonda"):
        humedad = [v - p["sesgo_sonda"] if v is not None else None for v in humedad]
    kalman = p["sincronizacion"] == "kalman"
    error_sonda = ERROR_SONDA_FRAC * (escala.fc - escala.pwp)  # puntos de la sonda (1σ)
    cl = _clima_por_hora(horas, clima_horas, p["factor_et0"])
    diario = _diario(cl)
    inicio = date.fromisoformat(str(p["inicio_cultivo"])[:10]) if p["inicio_cultivo"] else date.fromisoformat(horas[0][:10])
    t0 = datetime.fromisoformat(horas[0])
    decae = 1 - math.exp(-1 / p["tau_drenaje_h"])

    # Estado inicial: el indicado, la primera lectura disponible o capacidad de campo.
    primera = next((v for v in humedad if v is not None), None)
    if estado is not None:
        x, de = min(escala.xsat, max(-taw, float(estado["x"]))), min(tew, max(0.0, float(estado.get("de") or 0.0)))
        primera = None
    else:
        x, de = (escala.agua(primera) if primera is not None else 0.0), 0.0
    # Varianza del estado (mm²): la de la sonda si se arranca de una lectura; si no, una cuarta parte de la TAW (1σ).
    var = (error_sonda / escala.pendiente(x)) ** 2 if primera is not None else (0.25 * taw) ** 2
    alfa = 1.0  # escala del ruido del modelo que el filtro aprende de sus propias sorpresas
    ultima_medida, ultimo_dia = -10 ** 9, -1
    pasos, aplicado_total = [], 0.0
    regando = False
    sumas = {"lluvia": 0.0, "riego": 0.0, "etc": 0.0, "et_pot": 0.0, "dp": 0.0, "escorrentia": 0.0, "sincronizado": 0.0}
    x_inicial = x
    for i, t in enumerate(horas):
        ti = datetime.fromisoformat(t)
        dia = (ti - t0).days
        d = diario.get(i // 24, {"et0": 0, "hr_min": 45, "u2": 2})
        dias_cultivo = (ti.date() - inicio).days
        kcb = kcb_etapa(p["cultivo"], max(0, dias_cultivo)) if dias_cultivo >= 0 else KC_MIN
        aj = ajuste_clima(d["u2"], d["hr_min"], c["h"])
        if kcb > 0.45 and dias_cultivo > c["etapas"][0] + c["etapas"][1] * 0.5:
            kcb += aj
        kc_max = max(1.2 + aj, kcb + 0.05)
        fc = ((max(0.0, kcb - KC_MIN)) / (kc_max - KC_MIN)) ** (1 + 0.5 * c["h"]) if kc_max > KC_MIN else 0.0
        few = max(0.01, min(1 - min(fc, 0.99), p["fw"]))
        pp = min(0.8, max(0.1, p["p"] + 0.04 * (5 - kcb * d["et0"])))  # FAO-56 tabla 22, nota
        raw = pp * taw

        # Sincronización del estado con la medida (asimilación directa del estado).
        lectura = humedad[i]
        sincronizado = False
        if lectura is not None and not kalman:
            if (p["sincronizacion"] == "tras_huecos" and i - ultima_medida > p["hueco_h"]) or \
               (p["sincronizacion"] == "diaria" and ti.hour == 0 and dia != ultimo_dia):
                if i > 0:
                    sumas["sincronizado"] += escala.agua(lectura) - x
                x = escala.agua(lectura)
                sincronizado = i > 0
                ultimo_dia = dia
            ultima_medida = i

        et0 = cl[i]["et0"] or 0.0
        lluvia = (cl[i]["lluvia"] or 0.0) if p["lluvia"] else 0.0
        dr = max(0.0, -x)
        medido = riego_mm[i] if riego_mm is not None else None
        if medido is not None:
            riego = medido
        elif programa:
            h_ini, h_fin = programa.get("ventana", (0, 24))
            if dr > programa.get("umbral", 1.0) * raw:
                regando = True
            if regando and dr <= 0.05 * taw:
                regando = False
            mm_h = programa["mm_h"][i] if isinstance(programa["mm_h"], (list, tuple)) else programa["mm_h"]
            riego = mm_h if regando and h_ini <= ti.hour < h_fin else 0.0
        else:
            riego = 0.0

        # Evaporación (capa superficial) y transpiración.
        kr_ = kr(de, tew, rew)
        ke = min(kr_ * (kc_max - kcb), few * kc_max)
        ks_ = ks(dr, taw, raw)
        etc = (ks_ * kcb + ke) * et0
        de = min(tew, max(0.0, de - lluvia - riego / p["fw"] + ke * et0 / few))

        # Balance de la zona radicular con drenaje exponencial por encima de FC.
        x = x + lluvia + riego - etc
        escorrentia = max(0.0, x - escala.xsat)
        x -= escorrentia
        dp = x * decae if x > 0 else 0.0
        x -= dp
        if x < -taw:
            etc += x + taw  # no se puede extraer más agua que la disponible
            x = -taw

        # Filtro de Kalman: el modelo pierde precisión cada hora y la lectura de la sonda la recupera.
        inc = nu = nis = None
        if kalman:
            var = min(var + alfa * ruido_proceso(etc, riego, lluvia), (0.5 * taw) ** 2)
            if lectura is not None and (p["asimilar_cada_h"] <= 1 or (ti.hour == 0 and dia != ultimo_dia)):
                z = escala.agua(lectura)
                r = (error_sonda / escala.pendiente(z)) ** 2
                # Filtro adaptativo: si las sorpresas (z − x)² superan lo esperado (P + R), el modelo merece menos
                # confianza y su ruido crece; si son menores, decrece. Media móvil con peso 0,1 y límites 0,25–100.
                sorpresa = (z - x) ** 2 / (var + r)
                alfa = min(100.0, max(0.25, alfa * (1 + 0.1 * (min(sorpresa, 25.0) - 1))))
                nu, nis = round(lectura - escala.sonda(x), 3), round(sorpresa, 3)
                k = var / (var + r)
                nuevo = min(escala.xsat, max(-taw, x + k * (z - x)))
                sumas["sincronizado"] += nuevo - x
                x, var = nuevo, (1 - k) * var
                sincronizado = i > 0
                ultimo_dia = dia
            inc = round(2 * math.sqrt(var) * escala.pendiente(x), 2)  # ±2σ en puntos de la sonda
        sumas["lluvia"] += lluvia
        sumas["riego"] += riego
        sumas["etc"] += etc
        sumas["et_pot"] += (kcb + ke) * et0
        sumas["dp"] += dp
        sumas["escorrentia"] += escorrentia
        aplicado_total += riego
        pasos.append({"ts": t, "et0": round(et0, 4), "etc": round(etc, 4), "kcb": round(kcb, 3), "ke": round(ke, 3), "ks": round(ks_, 3),
                      "lluvia": round(lluvia, 3), "riego": round(riego, 3), "dp": round(dp, 4), "dr": round(max(0.0, -x), 3),
                      "exceso": round(max(0.0, x), 3), "raw": round(raw, 2), "taw": round(taw, 2),
                      "sim": round(escala.sonda(x), 2), "med": round(lectura, 2) if lectura is not None else None,
                      "sync": sincronizado, "inc": inc, "de": round(de, 3), "nu": nu, "nis": nis})
    sumas["delta_almacen"] = x - x_inicial
    sumas["cierre"] = sumas["lluvia"] + sumas["riego"] + sumas["sincronizado"] - sumas["etc"] - sumas["dp"] - sumas["escorrentia"] - sumas["delta_almacen"]
    return {"pasos": pasos, "balance_mm": {k: round(v, 3) for k, v in sumas.items()},
            "suelo": {"taw_mm": round(taw, 2), "tew_mm": round(tew, 2), "rew_mm": round(rew, 2)},
            "escala": {"pwp": escala.pwp, "fc": escala.fc, "sp": escala.sp},
            "kalman": {"alfa": round(alfa, 3)} if kalman else None}


def metricas(observado, simulado):
    """RMSE, MAE, sesgo, R², NSE y KGE (Gupta et al., 2009) sobre los pares con medida."""
    pares = [(o, s) for o, s in zip(observado, simulado) if o is not None and s is not None]
    n = len(pares)
    if n < 3:
        return {"n": n}
    o = [a for a, _ in pares]
    s = [b for _, b in pares]
    mo, ms = sum(o) / n, sum(s) / n
    so = math.sqrt(sum((a - mo) ** 2 for a in o) / n)
    ss = math.sqrt(sum((b - ms) ** 2 for b in s) / n)
    cov = sum((a - mo) * (b - ms) for a, b in pares) / n
    r = cov / (so * ss) if so > 0 and ss > 0 else 0.0
    sse = sum((b - a) ** 2 for a, b in pares)
    sst = sum((a - mo) ** 2 for a in o)
    kge = 1 - math.sqrt((r - 1) ** 2 + ((ss / so if so else 0) - 1) ** 2 + ((ms / mo if mo else 0) - 1) ** 2)
    return {"n": n, "rmse": round(math.sqrt(sse / n), 3), "mae": round(sum(abs(b - a) for a, b in pares) / n, 3),
            "sesgo": round(ms - mo, 3), "r2": round(r * r, 3), "nse": round(1 - sse / sst, 3) if sst > 0 else None, "kge": round(kge, 3)}


def clase(lectura, escala):
    """Clase agronómica (0 peligro, 1 estrés, 2 óptimo, 3 exceso, 4 saturación)."""
    if lectura < escala["pwp"]:
        return 0
    if lectura < escala["madp"]:
        return 1
    if lectura < escala["fc"]:
        return 2
    if lectura < escala["sp"]:
        return 3
    return 4


def acierto_clases(pasos, escala):
    pares = [(clase(p["med"], escala), clase(p["sim"], escala)) for p in pasos if p["med"] is not None]
    if not pares:
        return None
    return round(100 * sum(a == b for a, b in pares) / len(pares), 1)


def diagnostico(pasos):
    """Días con estrés (Ks < KS_ESTRES alguna hora) y riego que acabó drenando bajo las raíces."""
    dias_estres = len({p["ts"][:10] for p in pasos if p["ks"] < KS_ESTRES})
    riego = sum(p["riego"] for p in pasos)
    drenaje_tras_riego = 0.0
    for i, p in enumerate(pasos):
        if p["dp"] > 0 and any(q["riego"] > 0 for q in pasos[max(0, i - 24):i + 1]):
            drenaje_tras_riego += p["dp"]
    return {"dias": len({p["ts"][:10] for p in pasos}), "dias_estres": dias_estres, "riego_mm": round(riego, 1),
            "drenaje_tras_riego_mm": round(drenaje_tras_riego, 1),
            "eficiencia_pct": round(100 * max(0.0, 1 - drenaje_tras_riego / riego), 1) if riego > 0 else None}


def reducir(pasos, cada):
    """Reduce la resolución para enviarla al navegador: medias por bloque, sumas para flujos."""
    if cada <= 1:
        return pasos
    salida = []
    for k in range(0, len(pasos), cada):
        b = pasos[k:k + cada]
        med = [p["med"] for p in b if p["med"] is not None]
        f = dict(b[-1])
        for clave in ("et0", "etc", "lluvia", "riego", "dp"):
            f[clave] = round(sum(p[clave] for p in b), 4)
        f["ts"] = b[0]["ts"]
        f["sim"] = round(sum(p["sim"] for p in b) / len(b), 2)
        f["med"] = round(sum(med) / len(med), 2) if med else None
        f["ks"] = min(p["ks"] for p in b)
        f["sync"] = any(p["sync"] for p in b)
        salida.append(f)
    return salida

