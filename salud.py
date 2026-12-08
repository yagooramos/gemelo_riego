"""Salud del gemelo: cuánto se parece a la finca y cuánto se puede fiar de él.

Solo tiene sentido con sonda: sin lecturas el gemelo es un modelo y no hay con qué compararlo. Por zona:

- **Error de predicción a 24 h** (la fidelidad que importa para planificar el riego): desde el estado estimado de cada
  medianoche de la ventana se simula el día siguiente sin mirar la sonda, con el riego y la lluvia que hubo de verdad,
  y se compara con las lecturas. Se da su raíz del error cuadrático medio (RMSE) y su sesgo medio.
- **Error de predicción a 1 h**: RMSE de las innovaciones del filtro de Kalman (lectura menos estado previsto una hora
  antes) en la ventana reciente.
- **Consistencia del filtro**: la media del NIS (innovación² / varianza esperada P⁻ + R) debe caer en su intervalo
  del 95 %, χ²(N)/N (Bar-Shalom et al., 2001). Por encima, el filtro es «optimista»: cree que sabe el estado mejor de
  lo que lo sabe. Por debajo es «conservador»: su banda de incertidumbre es más ancha de lo necesario.
- **Confianza en el modelo**: el factor α con el que el filtro adaptativo ha tenido que inflar el ruido del modelo.

Con ellos, el estado de la zona: «sincronizado», «desviado» o «sin datos» (la sonda lleva más de `sin_datos_h` horas
callada). Está desviado si, a 24 h, el error (RMSE) supera un `desviacion_pct` % del tramo útil de la sonda (PWP–FC)
o el sesgo supera un `deriva_pct` %: el modelo se equivoca siempre hacia el mismo lado y conviene ajustarlo.
"""
import math

import balance_hidrico as bh
from configuracion import CONFIGURACION

UMBRALES = {"ventana_h": 72, "ventana_prediccion_h": 168, "desviacion_pct": 10, "deriva_pct": 3, "sin_datos_h": 6, "min_lecturas_dia": 12,
            **CONFIGURACION.get("salud", {})}
ESTADOS = ("sincronizado", "desviado", "sin_datos")


def intervalo_nis(n, z=1.959964):
    """Intervalo del 95 % de la media de n valores del NIS de un filtro consistente: χ²(n)/n, con la aproximación de
    Wilson–Hilferty (χ²ₚ(n) ≈ n·(1 − 2/(9n) + zₚ·√(2/(9n)))³)."""
    if n <= 0:
        return None
    a = 2 / (9 * n)
    return max(0.0, 1 - a - z * math.sqrt(a)) ** 3, (1 - a + z * math.sqrt(a)) ** 3


def _rmse(valores):
    return math.sqrt(sum(v * v for v in valores) / len(valores)) if valores else None


def prediccion_24h(pasos, horas, clima_horas, p, desde, hasta, minimo=None):
    """Errores (modelo − sonda, en puntos) al predecir 24 h sin sonda desde el estado estimado de cada medianoche.

    `pasos` es la simulación con el filtro de Kalman; `desde` y `hasta` acotan los índices (hasta = la hora actual).
    Devuelve (lista de errores, número de días evaluados).
    """
    minimo = UMBRALES["min_lecturas_dia"] if minimo is None else minimo
    libre = dict(p, sincronizacion="nunca", sesgo_sonda=0.0)  # las lecturas de `pasos` ya llevan restado el sesgo
    errores, dias = [], 0
    for k in range(max(0, desde), hasta - 23):
        if horas[k][11:13] != "00":
            continue
        tramo = range(k + 1, k + 25)
        medidas = [pasos[j]["med"] for j in tramo]
        if sum(v is not None for v in medidas) < minimo:
            continue
        x = pasos[k]
        estado = {"x": x["exceso"] - x["dr"], "de": x.get("de", 0.0)}
        sim = bh.simular(horas[k + 1:k + 25], clima_horas, [pasos[j]["riego"] for j in tramo], None, None, libre, estado=estado)["pasos"]
        errores += [s["sim"] - m for s, m in zip(sim, medidas) if m is not None]
        dias += 1
    return errores, dias


def zona(pasos, horas, ahora, clima_horas, p, escala, alfa=None, u=None):
    """Salud de una zona con sonda, o None si no tiene lecturas. `escala` es la `bh.Escala` de la zona."""
    u = {**UMBRALES, **(u or {})}
    con_dato = [k for k in range(0, min(len(pasos), ahora + 1)) if pasos[k]["med"] is not None]
    if not con_dato:
        return None
    rango = max(1e-6, escala.fc - escala.pwp)
    hace = ahora - con_dato[-1]
    desde = max(0, ahora - int(u["ventana_h"]) + 1)
    innov = [pasos[k] for k in range(desde, ahora + 1) if pasos[k].get("nu") is not None]
    n = len(innov)
    nus = [x["nu"] for x in innov]
    sesgo_1h = sum(nus) / n if n else None
    nis = sum(x["nis"] for x in innov) / n if n else None
    intervalo = intervalo_nis(n)
    errores, dias = prediccion_24h(pasos, horas, clima_horas, p, ahora - int(u["ventana_prediccion_h"]) + 1, ahora)
    rmse_24h = _rmse(errores)
    sesgo_24h = sum(errores) / len(errores) if errores else None
    limite, limite_sesgo = u["desviacion_pct"] / 100 * rango, u["deriva_pct"] / 100 * rango
    # Deriva: el modelo más seco que la sonda gasta más agua (o recibe menos) que la finca; más húmedo, al revés.
    deriva = None
    if sesgo_24h is not None and abs(sesgo_24h) > limite_sesgo:
        deriva = "seca_de_mas" if sesgo_24h < 0 else "seca_de_menos"
    if hace > u["sin_datos_h"]:
        estado = "sin_datos"
    elif (rmse_24h is not None and rmse_24h > limite) or deriva:
        estado = "desviado"
    else:
        estado = "sincronizado"
    consistencia = None
    if n:
        consistencia = "conservador" if nis < intervalo[0] else "optimista" if nis > intervalo[1] else "consistente"
    return {"estado": estado, "lecturas": len(con_dato), "ultima_lectura_h": hace,
            "rmse_24h": round(rmse_24h, 2) if rmse_24h is not None else None,
            "sesgo_24h": round(sesgo_24h, 2) if sesgo_24h is not None else None, "dias_24h": dias,
            "limite_24h": round(limite, 2), "limite_sesgo": round(limite_sesgo, 2), "deriva": deriva,
            "rmse_1h": round(_rmse(nus), 3) if n else None, "sesgo_1h": round(sesgo_1h, 3) if n else None, "innovaciones": n,
            "nis": round(nis, 2) if nis is not None else None,
            "nis_intervalo": [round(intervalo[0], 2), round(intervalo[1], 2)] if intervalo else None,
            "consistencia": consistencia,
            "alfa": alfa}


def resumen(zonas):
    """Estado de todo el gemelo a partir de las zonas: el peor de ellas, o «sin_sensores» si ninguna tiene sonda."""
    estados = [z["salud"]["estado"] for z in zonas if z.get("salud")]
    if not estados:
        return {"estado": "sin_sensores", "zonas_con_sonda": 0}
    peor = max(estados, key=lambda e: {"sincronizado": 0, "desviado": 1, "sin_datos": 2}[e])
    return {"estado": peor, "zonas_con_sonda": len(estados), "desviadas": estados.count("desviado"), "sin_datos": estados.count("sin_datos")}
