"""Alertas del gemelo: qué requiere atención en la finca, a partir del resultado de `gemelo.finca`.

Función pura: no consulta el clima ni vuelve a simular. Las comprobaciones que necesitan simular
(¿se puede aplazar un riego por lluvia?) las hace `gemelo.finca` y llegan ya resueltas en cada zona.
"""
from datetime import datetime

from configuracion import CONFIGURACION

UMBRALES = {"horizonte_estres_h": 48, "estres_critico_h": 24, "calor_c": 35, "helada_c": 0,
            "presion_critica_pct": 10, **CONFIGURACION.get("alertas", {})}
ORDEN = {"critica": 0, "aviso": 1, "info": 2}


def _cuando(ts):
    """«hoy 07:00», «mañana 07:00» o «jue 12 07:00», respecto a la primera hora de la serie que se considera ahora."""
    return datetime.fromisoformat(ts).strftime("%d/%m %H:%M")


def _alerta(nivel, tipo, titulo, detalle, cuando=None, zona=None, accion=None):
    return {"nivel": nivel, "tipo": tipo, "titulo": titulo, "detalle": detalle, "cuando_ts": cuando,
            "zona_id": zona["id"] if zona else None, "zona": zona["nombre"] if zona else None, "accion": accion}


def _fuera_de_rango(p):
    """Cuánto se sale una zona de su rango de presión, en % del límite (0 si está dentro)."""
    req, maxa = p.get("requerida"), p.get("max_admitida")
    pmin, pmax = p.get("min"), p.get("max")
    peor = 0.0
    if req and pmin is not None and pmin < req:
        peor = max(peor, 100 * (req - pmin) / req)
    if maxa and pmax is not None and pmax > maxa:
        peor = max(peor, 100 * (pmax - maxa) / maxa)
    return peor


def evaluar(resultado, presiones=None, umbrales=None):
    """Lista de alertas ordenada por gravedad y hora: [{nivel, tipo, titulo, detalle, cuando_ts, zona_id, zona, accion}]."""
    u = {**UMBRALES, **(umbrales or {})}
    alertas = []
    ahora = resultado.get("ahora", 0)
    for z in resultado.get("zonas", []):
        hoy, rec = z.get("hoy") or {}, z.get("recomendacion") or {}
        h = hoy.get("horas_hasta_estres")
        if h is not None and h <= u["horizonte_estres_h"]:
            serie = z["serie"]["ts"]
            cuando = serie[min(len(serie) - 1, ahora + h)]
            if h == 0:
                titulo, nivel = f"{z['nombre']} tiene estrés hídrico ahora", "critica"
            else:
                titulo = f"{z['nombre']} llegará a estrés hídrico en {h} h"
                nivel = "critica" if h < u["estres_critico_h"] else "aviso"
            detalle = ("Aun regando según el programa, al cultivo le faltará agua. "
                       + ("Con el caudal actual el riego no da abasto." if rec.get("caudal_suficiente") is False
                          else "Adelanta el riego o alarga el turno."))
            alertas.append(_alerta(nivel, "estres_proximo", titulo, detalle, cuando, z, "Adelantar el riego"))
        if rec.get("caudal_suficiente") is False and rec.get("horas_dia_necesarias") is not None:
            alertas.append(_alerta("aviso", "caudal_insuficiente", f"A {z['nombre']} le falta caudal",
                                   f"Necesita unas {rec['horas_dia_necesarias']:.1f} h de riego al día y la ventana de riego "
                                   f"es de {rec['horas_ventana']} h. Sube el caudal de la zona o elige una bomba mayor.",
                                   zona=z, accion="Revisar el caudal"))
        ap = z.get("aplazable")
        if ap:
            alertas.append(_alerta("info", "lluvia_aplaza", f"Puedes aplazar el riego de {z['nombre']}",
                                   f"Se esperan {ap['lluvia_mm']:.0f} mm de lluvia en las 48 h siguientes y, sin el riego del "
                                   f"{_cuando(ap['ts'])} ({ap['riego_mm']:.0f} mm), el cultivo no llega a estrés.",
                                   ap["ts"], z, "Aplazar el riego"))
        diag = z.get("diagnostico") or {}
        if (diag.get("drenaje_tras_riego_mm") or 0) >= 1 and (diag.get("eficiencia_pct") or 100) < 90:
            alertas.append(_alerta("aviso", "riego_excesivo", f"{z['nombre']} pierde agua por debajo de las raíces",
                                   f"Se drenan {diag['drenaje_tras_riego_mm']:.0f} mm tras regar (eficiencia "
                                   f"{diag['eficiencia_pct']:.0f} %). Acorta los turnos o riega más a menudo y menos cada vez.",
                                   zona=z, accion="Acortar los turnos"))
        # Salud del gemelo (0.18): si su predicción a 24 h se aleja de la sonda, el modelo necesita un ajuste.
        sal = z.get("salud") or {}
        desviado = sal.get("estado") == "desviado"
        if desviado:
            hacia = {"seca_de_mas": " Predice el suelo más seco de lo que está: el cultivo gasta menos agua (o recibe más) que en el modelo.",
                     "seca_de_menos": " Predice el suelo más húmedo de lo que está: el cultivo gasta más agua (o recibe menos) que en el modelo."}
            alertas.append(_alerta("aviso", "desviacion", f"El gemelo de {z['nombre']} se ha desviado de la finca",
                                   f"Al predecir 24 h sin mirar la sonda se equivoca {sal['rmse_24h']:.2f} puntos de media "
                                   f"(sesgo {sal['sesgo_24h']:+.2f}).{hacia.get(sal.get('deriva'), '')} Ajusta el modelo con las lecturas.",
                                   zona=z, accion="Ajustar el modelo"))
        # Sensores de campo (0.17): fugas, goteros atascados, agua con la válvula cerrada y sondas que fallan.
        for a in (z.get("sensores") or {}).get("anomalias") or []:
            if a["tipo"] == "calibrar" and desviado:
                continue  # ya lo pide la alerta de desviación
            alertas.append(_alerta(a["nivel"], a["tipo"], a["titulo"], a["detalle"], a.get("cuando_ts"), z, a.get("accion")))
        p = (presiones or {}).get(z["id"])
        if isinstance(p, dict):
            fuera = _fuera_de_rango(p)
            if fuera > 0:
                baja = p.get("requerida") and p.get("min") is not None and p["min"] < p["requerida"]
                alertas.append(_alerta("critica" if fuera > u["presion_critica_pct"] else "aviso", "presion",
                                       f"Presión {'baja' if baja else 'alta'} en {z['nombre']}",
                                       f"En el último cálculo de presión la zona queda un {fuera:.0f} % fuera de su rango. "
                                       "Revisa la bomba o el diámetro de las tuberías en el paso 4.",
                                       zona=z, accion="Ir a Calcular"))
    dep = resultado.get("deposito")
    if dep:
        util = dep["capacidad_m3"] - dep.get("reserva_m3", 0)
        horas = resultado.get("zonas", [{}])[0].get("serie", {}).get("ts", [])
        hoy = horas[ahora][:10] if horas else None
        peor = max(((d, v) for d, v in dep["diario_m3"].items() if hoy is None or d >= hoy), key=lambda x: x[1], default=None)
        if peor and peor[1] > util:
            alertas.append(_alerta("critica", "deposito", "El depósito no basta para un día de riego",
                                   f"El {peor[0][8:10]}/{peor[0][5:7]} hacen falta {peor[1]:.1f} m³ y el depósito solo tiene "
                                   f"{util:.1f} m³ útiles (capacidad menos reserva). Amplía el depósito o reparte el riego.",
                                   peor[0] + "T06:00", accion="Revisar el depósito"))
    t = resultado.get("tiempo") or {}
    horas = resultado.get("zonas", [{}])[0].get("serie", {}).get("ts", []) if resultado.get("zonas") else []
    futuras = [(horas[k], v) for k, v in enumerate(t.get("temp_c") or []) if k >= ahora and v is not None and k < len(horas)]
    if futuras:
        ts_max, t_max = max(futuras, key=lambda x: x[1])
        ts_min, t_min = min(futuras, key=lambda x: x[1])
        if t_max >= u["calor_c"]:
            alertas.append(_alerta("info", "calor", f"Calor fuerte: {t_max:.0f} °C",
                                   "El cultivo gastará más agua esos días; el programa propuesto ya lo tiene en cuenta. "
                                   "Comprueba que el depósito se rellena a tiempo.", ts_max))
        if t_min <= u["helada_c"]:
            alertas.append(_alerta("aviso", "helada", f"Riesgo de helada: {t_min:.0f} °C",
                                   "Protege los cultivos sensibles y vacía las tuberías expuestas para que no revienten.",
                                   ts_min, accion="Proteger la instalación"))
    copia = (resultado.get("clima") or {}).get("copia_guardada")
    if copia is not None:
        alertas.append(_alerta("info", "prevision_guardada", "Previsión sin actualizar",
                               f"No hay conexión: se usa la previsión guardada hace {copia:.0f} h."))
    # Dentro de cada nivel, por hora; las que no tienen hora (avisos generales) al final.
    return sorted(alertas, key=lambda a: (ORDEN[a["nivel"]], a["cuando_ts"] or "~"))
