"""Operación del gemelo digital: el bucle que lo mantiene sincronizado con la finca y le deja actuar sobre ella.

    finca ── lecturas (sondas, caudalímetros, pluviómetro) ──▶ gemelo: asimila, predice, diagnostica y planifica
      ▲                                                          │
      └──── confirmación ◀── equipo de campo ◀── órdenes de riego ┘

- **Gemelo en marcha** (tabla `gemelos`), uno por finca: activo o en pausa, en modo «asesor» (el gemelo propone y una
  persona aprueba cada orden) o «automático» (el gemelo aprueba las órdenes que pasan sus enclavamientos de seguridad).
- **Ciclo** (`ciclo`, `procesar`): con la finca guardada, sus lecturas y el clima se recalcula el gemelo; se registran
  las alertas nuevas y resueltas y los cambios de salud, y se replanifican las órdenes de las próximas `horizonte_h` h.
  El servicio de fondo (`Servicio`) lo repite cada `periodo_min` y en cuanto un equipo envía lecturas.
- **Órdenes** (tabla `ordenes`): propuesta → aprobada → enviada (el equipo la ha recogido) → en curso → ejecutada; o
  retenida (un enclavamiento pide revisarla), rechazada, anulada, caducada (pasó su hora sin enviarse), fallida o sin
  confirmar (el equipo no informó de ella). Hay a lo sumo una orden abierta del gemelo por zona, que sigue al plan
  (con histéresis: `tolerancia_min`, `cambio_pct`) sin crear y anular órdenes a cada ciclo. Las comprometidas (en el
  equipo, o aprobadas por una persona) no se tocan. El equipo recoge cada orden aprobada `antelacion_h` h antes de su
  hora; una que desaparece de su lista está anulada.
- **Equipos** (tabla `equipos`): registradores o controladores con su clave; de la clave solo se guarda su huella
  SHA-256. Envían lecturas y recogen y confirman órdenes por la API `/api/equipo/…`.
- **Registro** (tabla `eventos`): lo que pasa en el gemelo, con fecha y hora.
- **Nivel de integración** (Kritzinger et al., 2018), según los flujos automáticos que hay de verdad en las últimas
  `conectado_h` horas: modelo digital (ninguno), sombra digital (de la finca al gemelo) o gemelo digital (en los dos
  sentidos).

Las horas de las órdenes y del registro son las locales del ordenador, que se supone en la zona horaria de la finca.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
import threading
import uuid

import alertas as alertas_mod
from configuracion import CONFIGURACION, VERSION
import gemelo

OPERACION = {"periodo_min": 15, "horizonte_h": 24, "max_minutos_orden": 240, "min_minutos_orden": 1, "conectado_h": 24,
             "sin_confirmar_h": 2, "tolerancia_min": 90, "cambio_pct": 20, "eventos_lista": 200, "antelacion_h": 2,
             **CONFIGURACION.get("operacion", {})}
MODOS = {"asesor": "Asesor", "automatico": "Automático"}
ABIERTAS = ("propuesta", "retenida", "aprobada")  # aún no las tiene el equipo
EN_EQUIPO = ("enviada", "en_curso")
FINALES = ("ejecutada", "fallida", "rechazada", "anulada", "caducada", "sin_confirmar")
ESTADOS_ORDEN = ABIERTAS + EN_EQUIPO + FINALES
NIVELES = {
    "modelo": ("Modelo digital", "El gemelo se alimenta a mano: el diseño, el clima y los archivos que subes. "
                                 "Ningún equipo de la finca le envía datos por sí solo."),
    "sombra": ("Sombra digital", "Los datos de la finca llegan solos (un equipo envía sus lecturas) y el gemelo se "
                                 "sincroniza con ellos, pero sus decisiones no vuelven a la finca."),
    "gemelo": ("Gemelo digital", "Los datos van y vuelven solos: el equipo envía sus lecturas y recoge las órdenes de "
                                 "riego del gemelo, que confirma al ejecutarlas."),
}
# Averías que retienen una orden: regar con una fuga desperdicia agua y puede empeorarla.
RETENER = {"fuga": "posible fuga", "agua_valvula_cerrada": "sale agua con la válvula cerrada"}


def reloj():
    """Hora local del ordenador (sustituible en las pruebas)."""
    return datetime.now()


def _iso(dt):
    return dt.replace(microsecond=0).isoformat()


def _dt(texto):
    return datetime.fromisoformat(texto) if texto else None


def huella(clave):
    return hashlib.sha256(str(clave).encode()).hexdigest()


def _fmt(v, d=0):
    return f"{v:,.{d}f}".replace(",", " ").replace(".", ",")


def _cuando(dt):
    return dt.strftime("%d/%m %H:%M")


def plan(resultado, ahora, horizonte_h=None):
    """Riegos que propone el gemelo: el siguiente de cada zona (en las próximas `horizonte_h` horas, si se indica).

    Cada hora del gemelo cubre (H − 1 h, H], así que un riego que el modelo pone en la hora H empieza a las H − 1 h.
    Devuelve [{zona_id, zona, inicio (datetime), minutos, mm, litros, motivo, aplazable}].
    """
    salida = []
    i0 = resultado.get("ahora", 0)
    for z in resultado.get("zonas", []):
        ts, riego = z["serie"]["ts"], z["serie"]["riego"]
        k = next((j for j in range(i0 + 1, len(ts)) if riego[j] > 0), None)
        if k is None:
            continue
        f = k
        while f < len(ts) and riego[f] > 0:
            f += 1
        inicio = max(datetime.fromisoformat(ts[k]) - timedelta(hours=1), ahora.replace(second=0, microsecond=0))
        if horizonte_h is not None and inicio - ahora > timedelta(hours=horizonte_h):
            continue
        mm = sum(riego[k:f])
        lamina = z.get("lamina_mm_h") or 0
        minutos = mm / lamina * 60 if lamina else 0
        hoy = z.get("hoy") or {}
        motivo = f"Repone {_fmt(mm, 1)} mm: el suelo habrá gastado el agua fácil de extraer"
        if hoy.get("horas_hasta_estres") is not None:
            motivo += f"; sin regar, estrés en {hoy['horas_hasta_estres']} h"
        salida.append({"zona_id": z["id"], "zona": z["nombre"], "inicio": inicio, "minutos": minutos, "mm": mm,
                       "litros": mm * z["area_m2"], "motivo": motivo + ".", "aplazable": z.get("aplazable")})
    return salida


def enclavamientos(item, alertas):
    """Motivos para retener una orden hasta que una persona la revise (fuga, presión muy fuera de rango, depósito)."""
    motivos = []
    for a in alertas or []:
        if a.get("zona_id") == item["zona_id"] and a["tipo"] in RETENER and a["nivel"] in ("aviso", "critica"):
            motivos.append(f"{RETENER[a['tipo']].capitalize()}: revisa la instalación antes de regar.")
        elif a.get("zona_id") == item["zona_id"] and a["tipo"] == "presion" and a["nivel"] == "critica":
            motivos.append("La presión queda muy fuera de rango: revisa la bomba antes de regar.")
        elif a["tipo"] == "deposito" and a["nivel"] == "critica":
            motivos.append("El depósito no basta para el riego del día.")
    return list(dict.fromkeys(motivos))


def nivel(equipos, activo, ahora=None, conectado_h=None):
    """Nivel de integración según los flujos automáticos de las últimas horas (Kritzinger et al., 2018)."""
    ahora = ahora or reloj()
    limite = ahora - timedelta(hours=OPERACION["conectado_h"] if conectado_h is None else conectado_h)
    envia = [e for e in equipos if e.get("lecturas_ts") and _dt(e["lecturas_ts"]) >= limite]
    recoge = [e for e in equipos if e.get("ordenes_ts") and _dt(e["ordenes_ts"]) >= limite]
    if envia and recoge and activo:
        ident, siguiente = "gemelo", None
    elif envia:
        ident = "sombra"
        siguiente = ("Pon el gemelo en marcha y conecta un equipo que recoja sus órdenes de riego." if not activo else
                     "Falta que un equipo recoja las órdenes de riego del gemelo (GET /api/equipo/ordenes).")
    else:
        ident = "modelo"
        siguiente = "Conecta un equipo que envíe las lecturas de la finca por la API (o la finca simulada)."
    usados = envia + recoge
    nombre, detalle = NIVELES[ident]
    return {"id": ident, "nombre": nombre, "detalle": detalle, "siguiente": siguiente,
            "simulado": bool(usados) and all(e.get("simulado") for e in usados),
            "entrada": bool(envia), "salida": bool(recoge and activo)}


class Operacion:
    """Estado persistente del gemelo en marcha de cada finca, sobre la base de datos del servidor."""

    def __init__(self, repo):
        self.repo = repo
        self.lock = threading.RLock()
        self.despertar = None  # lo pone el servicio de fondo: avisa de que hay lecturas nuevas
        with repo.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS gemelos (finca TEXT PRIMARY KEY, activo INTEGER, modo TEXT, creado TEXT,
                actualizado TEXT, caudales TEXT, presiones TEXT, ultimo_ciclo TEXT, motivo TEXT, ultimo TEXT, error TEXT, memoria TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS equipos (id TEXT PRIMARY KEY, finca TEXT, nombre TEXT, clave TEXT UNIQUE,
                simulado INTEGER, creado TEXT, contacto TEXT, lecturas_ts TEXT, ordenes_ts TEXT, eliminado INTEGER DEFAULT 0)""")
            db.execute("""CREATE TABLE IF NOT EXISTS ordenes (id TEXT PRIMARY KEY, finca TEXT, zona TEXT, zona_nombre TEXT,
                inicio TEXT, minutos REAL, litros REAL, mm REAL, estado TEXT, origen TEXT, motivo TEXT, retencion TEXT,
                creada TEXT, actualizada TEXT, historial TEXT, resultado TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, finca TEXT, ts TEXT, tipo TEXT,
                nivel TEXT, zona TEXT, texto TEXT, datos TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS eventos_finca ON eventos (finca, id)")
            db.execute("CREATE INDEX IF NOT EXISTS ordenes_finca ON ordenes (finca, estado)")

    # ---------- Registro ----------
    def evento(self, finca, tipo, texto, nivel="info", zona=None, datos=None, db=None):
        fila = (finca, _iso(reloj()), tipo, nivel, zona, texto, json.dumps(datos, ensure_ascii=False) if datos else None)
        sql = "INSERT INTO eventos (finca,ts,tipo,nivel,zona,texto,datos) VALUES (?,?,?,?,?,?,?)"
        if db is not None:
            db.execute(sql, fila)
        else:
            with self.repo.connect() as c:
                c.execute(sql, fila)

    def eventos(self, finca, limite=None):
        limite = max(1, min(5000, int(limite or OPERACION["eventos_lista"])))
        with self.repo.connect() as db:
            rows = db.execute("SELECT id,ts,tipo,nivel,zona,texto,datos FROM eventos WHERE finca=? ORDER BY id DESC LIMIT ?",
                              (finca, limite)).fetchall()
        return [{"id": r[0], "ts": r[1], "tipo": r[2], "nivel": r[3], "zona": r[4], "texto": r[5],
                 "datos": json.loads(r[6]) if r[6] else None} for r in rows]

    # ---------- Gemelo en marcha ----------
    def _fila(self, finca, db=None):
        def leer(c):
            return c.execute("SELECT activo,modo,creado,actualizado,caudales,presiones,ultimo_ciclo,motivo,error,memoria "
                             "FROM gemelos WHERE finca=?", (finca,)).fetchone()
        r = leer(db) if db is not None else None
        if db is None:
            with self.repo.connect() as c:
                r = leer(c)
        if not r:
            return None
        return {"activo": bool(r[0]), "modo": r[1], "creado": r[2], "actualizado": r[3],
                "caudales": json.loads(r[4]) if r[4] else None, "presiones": json.loads(r[5]) if r[5] else None,
                "ultimo_ciclo": r[6], "motivo": r[7], "error": r[8], "memoria": json.loads(r[9]) if r[9] else {}}

    def activos(self):
        with self.repo.connect() as db:
            return [r[0] for r in db.execute("SELECT finca FROM gemelos WHERE activo=1")]

    def activar(self, finca, modo=None):
        modo = modo or "asesor"
        if modo not in MODOS:
            raise ValueError("Modo no válido (asesor o automatico)")
        ahora = _iso(reloj())
        with self.lock, self.repo.connect() as db:
            if self._fila(finca, db):
                db.execute("UPDATE gemelos SET activo=1, modo=?, actualizado=? WHERE finca=?", (modo, ahora, finca))
            else:
                db.execute("INSERT INTO gemelos (finca,activo,modo,creado,actualizado,memoria) VALUES (?,1,?,?,?,'{}')",
                           (finca, modo, ahora, ahora))
            self.evento(finca, "gemelo_activado", f"Gemelo en marcha en modo {MODOS[modo].lower()}: se sincroniza solo "
                        f"cada {OPERACION['periodo_min']} min y en cuanto llegan lecturas.", db=db)
        self._despertar(finca)

    def pausar(self, finca):
        with self.lock, self.repo.connect() as db:
            if not self._fila(finca, db):
                raise ValueError("El gemelo de esta finca no está en marcha")
            db.execute("UPDATE gemelos SET activo=0, actualizado=? WHERE finca=?", (_iso(reloj()), finca))
            anuladas = self._anular_abiertas(db, finca, "El gemelo está en pausa.")
            self.evento(finca, "gemelo_pausado", "Gemelo en pausa: deja de sincronizarse solo y no envía órdenes"
                        + (f" ({anuladas} sin enviar, anuladas)." if anuladas else "."), db=db)

    def cambiar_modo(self, finca, modo):
        if modo not in MODOS:
            raise ValueError("Modo no válido (asesor o automatico)")
        with self.lock, self.repo.connect() as db:
            g = self._fila(finca, db)
            if not g:
                raise ValueError("Pon el gemelo en marcha antes de elegir el modo")
            if g["modo"] == modo:
                return
            db.execute("UPDATE gemelos SET modo=?, actualizado=? WHERE finca=?", (modo, _iso(reloj()), finca))
            texto = ("Modo automático: el gemelo aprueba sus órdenes si pasan los enclavamientos de seguridad." if modo == "automatico"
                     else "Modo asesor: el gemelo propone las órdenes y una persona aprueba cada una.")
            self.evento(finca, "modo", texto, db=db)
            if modo == "automatico":
                for o in self._ordenes(db, finca, ("propuesta",)):
                    self._cambiar(db, o, "aprobada", "Aprobada por el gemelo (modo automático).")
        self._despertar(finca)

    def guardar_hidraulica(self, finca, caudales, presiones):
        """Caudales y presiones del último cálculo con EPANET: los usa el ciclo de fondo (sin ellos, se conservan los anteriores)."""
        with self.repo.connect() as db:
            db.execute("UPDATE gemelos SET caudales=COALESCE(?, caudales), presiones=COALESCE(?, presiones) WHERE finca=?",
                       (json.dumps(caudales) if isinstance(caudales, dict) else None,
                        json.dumps(presiones) if isinstance(presiones, dict) else None, finca))

    def ultimo(self, finca):
        with self.repo.connect() as db:
            r = db.execute("SELECT ultimo FROM gemelos WHERE finca=?", (finca,)).fetchone()
        return json.loads(r[0]) if r and r[0] else None

    def _despertar(self, finca):
        if self.despertar:
            self.despertar(finca)

    # ---------- Equipos ----------
    def nuevo_equipo(self, finca, nombre, simulado=False):
        """Registra un equipo y devuelve (equipo, clave). La clave solo se muestra ahora: se guarda su huella."""
        nombre = str(nombre or "").strip()[:60] or ("Finca simulada" if simulado else "Equipo de campo")
        clave = "gdr_" + secrets.token_urlsafe(24)
        equipo = {"id": uuid.uuid4().hex[:12], "finca": finca, "nombre": nombre, "simulado": bool(simulado), "creado": _iso(reloj())}
        with self.repo.connect() as db:
            db.execute("INSERT INTO equipos (id,finca,nombre,clave,simulado,creado) VALUES (?,?,?,?,?,?)",
                       (equipo["id"], finca, nombre, huella(clave), int(simulado), equipo["creado"]))
            self.evento(finca, "equipo", f"Equipo «{nombre}» dado de alta{' (simulado)' if simulado else ''}.", db=db)
        return equipo, clave

    def quitar_equipo(self, finca, ident):
        with self.repo.connect() as db:
            r = db.execute("SELECT nombre FROM equipos WHERE id=? AND finca=? AND eliminado=0", (ident, finca)).fetchone()
            if not r:
                raise KeyError("Equipo no encontrado")
            db.execute("UPDATE equipos SET eliminado=1 WHERE id=?", (ident,))
            self.evento(finca, "equipo", f"Equipo «{r[0]}» dado de baja: su clave ya no sirve.", db=db)

    def equipos(self, finca):
        with self.repo.connect() as db:
            rows = db.execute("SELECT id,nombre,simulado,creado,contacto,lecturas_ts,ordenes_ts FROM equipos "
                              "WHERE finca=? AND eliminado=0 ORDER BY creado", (finca,)).fetchall()
        return [{"id": r[0], "nombre": r[1], "simulado": bool(r[2]), "creado": r[3], "contacto": r[4],
                 "lecturas_ts": r[5], "ordenes_ts": r[6]} for r in rows]

    def autenticar(self, clave):
        """Equipo de una clave válida (y anota su contacto) o None."""
        if not clave:
            return None
        with self.repo.connect() as db:
            r = db.execute("SELECT id,finca,nombre,simulado,lecturas_ts FROM equipos WHERE clave=? AND eliminado=0",
                           (huella(clave),)).fetchone()
            if not r:
                return None
            db.execute("UPDATE equipos SET contacto=? WHERE id=?", (_iso(reloj()), r[0]))
        return {"id": r[0], "finca": r[1], "nombre": r[2], "simulado": bool(r[3]), "lecturas_ts": r[4]}

    def lecturas_recibidas(self, equipo, guardadas, horas):
        """Anota que un equipo ha enviado lecturas, lo registra si es la primera vez o tras un silencio, y despierta el ciclo."""
        ahora = reloj()
        anterior = _dt(equipo.get("lecturas_ts"))
        with self.repo.connect() as db:
            db.execute("UPDATE equipos SET lecturas_ts=? WHERE id=?", (_iso(ahora), equipo["id"]))
            if anterior is None or ahora - anterior > timedelta(hours=OPERACION["sin_confirmar_h"]) or horas > 24:
                que = "empieza a enviar" if anterior is None else "vuelve a enviar" if horas <= 24 else "envía"
                self.evento(equipo["finca"], "lecturas", f"«{equipo['nombre']}» {que} lecturas: {_fmt(guardadas)} de {_fmt(horas)} "
                            f"{'hora' if horas == 1 else 'horas'}.", datos={"equipo": equipo["id"], "lecturas": guardadas}, db=db)
        self._despertar(equipo["finca"])

    # ---------- Órdenes ----------
    @staticmethod
    def _orden(r):
        return {"id": r[0], "finca": r[1], "zona": r[2], "zona_nombre": r[3], "inicio": r[4], "minutos": r[5], "litros": r[6],
                "mm": r[7], "estado": r[8], "origen": r[9], "motivo": r[10], "retencion": json.loads(r[11]) if r[11] else [],
                "creada": r[12], "actualizada": r[13], "historial": json.loads(r[14]) if r[14] else [],
                "resultado": json.loads(r[15]) if r[15] else None}

    _COLS = "id,finca,zona,zona_nombre,inicio,minutos,litros,mm,estado,origen,motivo,retencion,creada,actualizada,historial,resultado"

    def _ordenes(self, db, finca, estados=None):
        sql, params = f"SELECT {self._COLS} FROM ordenes WHERE finca=?", [finca]
        if estados:
            sql += f" AND estado IN ({','.join('?' * len(estados))})"
            params += list(estados)
        return [self._orden(r) for r in db.execute(sql + " ORDER BY inicio", params)]

    def ordenes(self, finca, limite=60):
        """Órdenes vivas y las últimas terminadas, las más recientes primero."""
        with self.repo.connect() as db:
            rows = db.execute(f"SELECT {self._COLS} FROM ordenes WHERE finca=? ORDER BY "
                              "CASE WHEN estado IN ('propuesta','retenida','aprobada','enviada','en_curso') THEN 0 ELSE 1 END, "
                              "inicio DESC LIMIT ?", (finca, limite)).fetchall()
        return [self._orden(r) for r in rows]

    def _cambiar(self, db, o, estado, nota, resultado=None, por=None, **campos):
        paso = {"ts": _iso(reloj()), "estado": estado, "nota": nota}
        if por:
            paso["por"] = por
        historial = o["historial"] + [paso]
        sets = {"estado": estado, "actualizada": _iso(reloj()), "historial": json.dumps(historial, ensure_ascii=False), **campos}
        if resultado is not None:
            sets["resultado"] = json.dumps(resultado, ensure_ascii=False)
        db.execute(f"UPDATE ordenes SET {', '.join(k + '=?' for k in sets)} WHERE id=?", [*sets.values(), o["id"]])
        o.update(estado=estado, historial=historial)
        texto = {"propuesta": "vuelve a estar propuesta", "aprobada": "aprobada", "rechazada": "rechazada", "anulada": "anulada",
                 "caducada": "caducada sin enviarse",
                 "enviada": "entregada al equipo", "en_curso": "en curso", "ejecutada": "ejecutada", "fallida": "fallida",
                 "sin_confirmar": "sin confirmar por el equipo", "retenida": "retenida"}[estado]
        nivel = "aviso" if estado in ("fallida", "sin_confirmar", "retenida", "caducada") else "info"
        self.evento(o["finca"], "orden", f"Orden de {o['zona_nombre']} ({_cuando(_dt(o['inicio']))}, {_fmt(o['minutos'])} min) {texto}. {nota}".strip(),
                    nivel, o["zona"], {"orden": o["id"], "estado": estado}, db=db)

    def _crear(self, db, finca, item, estado, origen, retencion=(), nota=""):
        o = {"id": uuid.uuid4().hex[:12], "finca": finca, "zona": item["zona_id"], "zona_nombre": item["zona"],
             "inicio": item["inicio"].strftime("%Y-%m-%dT%H:%M"), "minutos": round(item["minutos"], 1),
             "litros": round(item["litros"], 1), "mm": round(item["mm"], 2), "estado": estado, "origen": origen,
             "motivo": item["motivo"], "retencion": list(retencion), "creada": _iso(reloj()), "historial": [], "resultado": None}
        o["historial"] = [{"ts": o["creada"], "estado": estado, "nota": nota}]
        db.execute(f"INSERT INTO ordenes ({self._COLS}) VALUES ({','.join('?' * 16)})",
                   (o["id"], finca, o["zona"], o["zona_nombre"], o["inicio"], o["minutos"], o["litros"], o["mm"], estado, origen,
                    o["motivo"], json.dumps(o["retencion"], ensure_ascii=False), o["creada"], o["creada"],
                    json.dumps(o["historial"], ensure_ascii=False), None))
        quien = "Orden manual" if origen == "usuario" else "El gemelo propone" if estado == "propuesta" else \
            "El gemelo retiene" if estado == "retenida" else "El gemelo aprueba"
        detalle = f" {o['retencion'][0]}" if estado == "retenida" and o["retencion"] else f" {nota}" if nota else ""
        self.evento(finca, "orden", f"{quien}: regar {item['zona']} el {_cuando(item['inicio'])} durante {_fmt(o['minutos'])} min "
                    f"({_fmt(o['litros'])} L).{detalle}", "aviso" if estado == "retenida" else "info", o["zona"],
                    {"orden": o["id"], "estado": estado}, db=db)
        return o

    def _anular_abiertas(self, db, finca, nota, zona=None):
        n = 0
        for o in self._ordenes(db, finca, ABIERTAS):
            if o["origen"] == "gemelo" and (zona is None or o["zona"] == zona):
                self._cambiar(db, o, "anulada", nota)
                n += 1
        return n

    @staticmethod
    def comprometida(o):
        """Una orden que el gemelo ya no toca: la tiene el equipo o la ha aprobado una persona (o la pidió)."""
        return o["estado"] in EN_EQUIPO or (o["estado"] == "aprobada" and (
            o["origen"] == "usuario" or any(h.get("por") == "usuario" for h in o["historial"])))

    def replanificar(self, db, finca, items, alertas, modo, memoria, ahora=None):
        """Ajusta las órdenes al plan del gemelo.

        Caduca las que pasaron su hora sin llegar al equipo y marca sin confirmar las que el equipo no confirmó. Cada
        zona tiene como mucho una orden abierta del gemelo: si el plan cambia, la orden se ajusta (hora, minutos,
        retención) en vez de crear otra, y si el plan ya no la necesita, se anula. Las órdenes comprometidas (en el
        equipo o aprobadas por una persona) no se tocan, y mientras una zona tenga una no se le propone otra: el gemelo
        replanifica esa zona cuando el equipo confirma el riego y llegan sus lecturas."""
        ahora = ahora or reloj()
        horizonte = timedelta(hours=OPERACION["horizonte_h"])
        vivas = self._ordenes(db, finca, ABIERTAS + EN_EQUIPO)
        for o in vivas:
            fin = _dt(o["inicio"]) + timedelta(minutes=o["minutos"])
            if o["estado"] in ABIERTAS and fin < ahora:
                self._cambiar(db, o, "caducada", "Pasó su hora sin llegar al equipo.")
            elif o["estado"] in EN_EQUIPO and fin + timedelta(hours=OPERACION["sin_confirmar_h"]) < ahora:
                self._cambiar(db, o, "sin_confirmar", "El equipo no ha informado de su ejecución.")
        vivas = [o for o in vivas if o["estado"] in ABIERTAS + EN_EQUIPO]
        tolerancia = timedelta(minutes=OPERACION["tolerancia_min"])
        aplazados = set(memoria.get("aplazados", []))
        planificadas = set()

        def anular(o, nota):
            self._cambiar(db, o, "anulada", nota)
            vivas.remove(o)

        for item in items:
            planificadas.add(item["zona_id"])
            if item["minutos"] > OPERACION["max_minutos_orden"]:  # riego largo: la orden cubre su primera parte
                f = OPERACION["max_minutos_orden"] / item["minutos"]
                item.update(minutos=item["minutos"] * f, litros=item["litros"] * f, mm=item["mm"] * f)
            propias = [o for o in vivas if o["zona"] == item["zona_id"]]
            libres = [o for o in propias if o["estado"] in ABIERTAS and o["origen"] == "gemelo" and not self.comprometida(o)]
            if any(self.comprometida(o) for o in propias):
                for o in libres:
                    anular(o, "La zona ya tiene un riego comprometido.")
                continue
            for o in libres[1:]:
                anular(o, "Orden repetida.")
            abierta = libres[0] if libres else None
            if item["minutos"] < OPERACION["min_minutos_orden"]:
                if abierta:
                    anular(abierta, "El riego previsto es demasiado corto.")
                continue
            ap = item.get("aplazable")
            if ap and modo == "automatico":
                clave = f"{item['zona_id']}|{ap['ts']}"
                if clave not in aplazados:
                    aplazados.add(clave)
                    self.evento(finca, "aplazado", f"El gemelo aplaza el riego de {item['zona']}: se esperan {_fmt(ap['lluvia_mm'])} mm "
                                "de lluvia y el cultivo no llegará a estrés.", zona=item["zona_id"], db=db)
                if abierta:
                    anular(abierta, "Aplazada: se espera lluvia suficiente.")
                continue
            retencion = enclavamientos(item, alertas)
            if abierta is None and item["inicio"] - ahora > horizonte:
                continue  # aún queda lejos: se propondrá cuando entre en el horizonte
            if abierta is None:
                nota = f"Se puede aplazar: se esperan {_fmt(ap['lluvia_mm'])} mm de lluvia." if ap else ""
                if retencion:
                    self._crear(db, finca, item, "retenida", "gemelo", retencion)
                else:
                    self._crear(db, finca, item, "aprobada" if modo == "automatico" else "propuesta", "gemelo", nota=nota)
                continue
            # La orden abierta de la zona sigue al plan (aunque se haya ido más allá del horizonte: no se anula por eso).
            # Los retoques pequeños se aplican sin más; solo un cambio de hora mayor que la tolerancia queda en el registro.
            movida = abs(_dt(abierta["inicio"]) - item["inicio"]) > tolerancia
            cambio = abs(item["minutos"] - abierta["minutos"]) > OPERACION["cambio_pct"] / 100 * max(1, abierta["minutos"])
            if movida or cambio:
                inicio = item["inicio"].strftime("%Y-%m-%dT%H:%M")
                db.execute("UPDATE ordenes SET inicio=?, minutos=?, litros=?, mm=?, motivo=?, actualizada=? WHERE id=?",
                           (inicio, round(item["minutos"], 1), round(item["litros"], 1), round(item["mm"], 2), item["motivo"],
                            _iso(reloj()), abierta["id"]))
                abierta.update(inicio=inicio, minutos=round(item["minutos"], 1), litros=round(item["litros"], 1))
            if movida:
                self.evento(finca, "orden", f"El gemelo mueve el riego de {item['zona']} al {_cuando(item['inicio'])} "
                            f"({_fmt(item['minutos'])} min, {_fmt(item['litros'])} L).", "info", item["zona_id"],
                            {"orden": abierta["id"], "estado": abierta["estado"]}, db=db)
            if abierta["estado"] in ("propuesta", "aprobada") and retencion:
                db.execute("UPDATE ordenes SET retencion=? WHERE id=?", (json.dumps(retencion, ensure_ascii=False), abierta["id"]))
                self._cambiar(db, abierta, "retenida", retencion[0])
            elif abierta["estado"] == "retenida" and not retencion:
                db.execute("UPDATE ordenes SET retencion='[]' WHERE id=?", (abierta["id"],))
                self._cambiar(db, abierta, "aprobada" if modo == "automatico" else "propuesta",
                              "Ya no hay motivo para retenerla." + (" Aprobada por el gemelo (modo automático)." if modo == "automatico" else ""))
        for o in list(vivas):
            if o["zona"] not in planificadas and o["estado"] in ABIERTAS and o["origen"] == "gemelo" and not self.comprometida(o):
                anular(o, "El gemelo ya no ve necesario este riego.")
        memoria["aplazados"] = sorted(aplazados)[-50:]

    def decidir(self, finca, ident, decision):
        """Decisión de una persona sobre una orden: aprobar, rechazar o anular."""
        destinos = {"aprobar": ("aprobada", ("propuesta", "retenida")), "rechazar": ("rechazada", ("propuesta", "retenida")),
                    "anular": ("anulada", ("aprobada", "enviada", "en_curso"))}
        if decision not in destinos:
            raise ValueError("Decisión no válida (aprobar, rechazar o anular)")
        estado, desde = destinos[decision]
        with self.lock, self.repo.connect() as db:
            o = next((x for x in self._ordenes(db, finca) if x["id"] == ident), None)
            if not o:
                raise KeyError("Orden no encontrada")
            if o["estado"] not in desde:
                raise ValueError(f"La orden está {o['estado'].replace('_', ' ')}: ya no se puede {decision}")
            nota = {"aprobada": "Aprobada por el usuario.", "rechazada": "Rechazada por el usuario.",
                    "anulada": "Anulada por el usuario" + (": el equipo la cancelará al no verla en su lista." if o["estado"] in EN_EQUIPO else ".")}[estado]
            self._cambiar(db, o, estado, nota, por="usuario")
            return o

    def regar(self, finca, proyecto, zona_id, minutos, caudales=None):
        """Orden manual: regar una zona ya, durante unos minutos. Queda aprobada."""
        try:
            minutos = float(minutos)
        except (TypeError, ValueError):
            raise ValueError("Indica los minutos de riego") from None
        if not 1 <= minutos <= OPERACION["max_minutos_orden"]:
            raise ValueError(f"Los minutos de riego deben estar entre 1 y {OPERACION['max_minutos_orden']}")
        n = next((x for x in proyecto.get("nodos", []) if x.get("tipo") == "zona" and x.get("id") == zona_id), None)
        if not n:
            raise ValueError("La zona no existe en la finca")
        q = (caudales or {}).get(zona_id) or n.get("caudal_m3h") or gemelo.ZONA_DEFECTO["caudal_m3h"]
        area = gemelo.area_riego(n) or 1.0
        litros = float(q) * 1000 * minutos / 60
        item = {"zona_id": zona_id, "zona": n.get("nombre", zona_id), "inicio": reloj().replace(second=0, microsecond=0),
                "minutos": minutos, "litros": litros, "mm": litros / area, "motivo": "Riego manual pedido desde el gemelo."}
        with self.lock, self.repo.connect() as db:
            return self._crear(db, finca, item, "aprobada", "usuario")

    def entregar(self, equipo):
        """Órdenes vigentes para un equipo: las que ya tiene y las aprobadas que empiezan en las próximas `antelacion_h` horas
        (hasta entonces el gemelo aún puede moverlas). Marca las nuevas como enviadas."""
        ahora = reloj()
        limite = ahora + timedelta(hours=OPERACION["antelacion_h"])
        with self.lock, self.repo.connect() as db:
            db.execute("UPDATE equipos SET ordenes_ts=? WHERE id=?", (_iso(ahora), equipo["id"]))
            g = self._fila(equipo["finca"], db)
            salida = []
            for o in self._ordenes(db, equipo["finca"], ("aprobada",) + EN_EQUIPO):
                if o["estado"] == "aprobada":
                    if not (g and g["activo"]) or _dt(o["inicio"]) > limite:
                        continue
                    self._cambiar(db, o, "enviada", f"Recogida por «{equipo['nombre']}».")
                salida.append({"id": o["id"], "zona": o["zona"], "zona_nombre": o["zona_nombre"], "inicio": o["inicio"],
                               "minutos": o["minutos"], "litros": o["litros"], "estado": o["estado"]})
        return salida

    def informar(self, equipo, ident, datos):
        """Un equipo informa de una orden: en curso, ejecutada (con los litros) o fallida."""
        estado = (datos or {}).get("estado")
        if estado not in ("en_curso", "ejecutada", "fallida"):
            raise ValueError("Estado no válido (en_curso, ejecutada o fallida)")
        litros = datos.get("litros")
        if litros is not None and (isinstance(litros, bool) or not isinstance(litros, (int, float)) or not 0 <= litros < 1e7):
            raise ValueError("Litros no válidos")
        with self.lock, self.repo.connect() as db:
            o = next((x for x in self._ordenes(db, equipo["finca"]) if x["id"] == ident), None)
            if not o:
                raise KeyError("Orden no encontrada")
            if o["estado"] == estado:
                return o
            permitidos = {"en_curso": ("enviada",), "ejecutada": ("enviada", "en_curso"), "fallida": ("enviada", "en_curso")}[estado]
            if o["estado"] not in permitidos:
                raise ValueError(f"La orden está {o['estado'].replace('_', ' ')}")
            resultado = {k: datos.get(k) for k in ("litros", "inicio", "fin", "nota") if datos.get(k) is not None}
            nota = str(datos.get("nota") or "")[:200]
            if estado == "ejecutada" and litros is not None and o["litros"]:
                pct = 100 * litros / o["litros"]
                resultado["cumplimiento_pct"] = round(pct, 1)
                nota = f"{_fmt(litros)} L de {_fmt(o['litros'])} L previstos ({_fmt(pct)} %)." + (" " + nota if nota else "")
            self._cambiar(db, o, estado, nota, resultado=resultado or None)
            if estado == "ejecutada" and resultado.get("cumplimiento_pct") is not None and abs(resultado["cumplimiento_pct"] - 100) > 15:
                self.evento(o["finca"], "orden", f"{o['zona_nombre']} ha recibido un {_fmt(resultado['cumplimiento_pct'])} % del agua "
                            "prevista: revisa goteros, filtro y caudalímetro.", "aviso", o["zona"], {"orden": o["id"]}, db=db)
            return o

    # ---------- Ciclo ----------
    def procesar(self, finca, resultado, motivo="usuario"):
        """Tras calcular el gemelo de una finca en marcha: registro de alertas y salud, órdenes y último resultado."""
        with self.lock, self.repo.connect() as db:
            g = self._fila(finca, db)
            if not g or not g["activo"]:
                return None
            memoria = g["memoria"] or {}
            alertas = resultado.get("alertas") or []
            # Alertas nuevas y resueltas (sin las informativas, que cambian a menudo).
            actuales = {f"{a['tipo']}|{a.get('zona_id') or ''}": a for a in alertas if a["nivel"] != "info"}
            previas = memoria.get("alertas", {})
            for k in sorted(actuales.keys() - previas.keys()):
                a = actuales[k]
                self.evento(finca, "alerta", a["titulo"] + ".", a["nivel"], a.get("zona_id"), {"tipo": a["tipo"]}, db=db)
            for k in sorted(previas.keys() - actuales.keys()):
                self.evento(finca, "alerta_resuelta", f"Resuelto: {previas[k]}.", "info", k.split("|")[1] or None, {"tipo": k.split("|")[0]}, db=db)
            memoria["alertas"] = {k: a["titulo"] for k, a in actuales.items()}
            # Salud: cada cambio de estado de una zona queda registrado.
            salud_prev = memoria.get("salud", {})
            salud_act = {}
            for z in resultado.get("zonas", []):
                s = z.get("salud")
                if not s:
                    continue
                salud_act[z["id"]] = s["estado"]
                if salud_prev.get(z["id"]) != s["estado"]:
                    error = f"error a 24 h de {_fmt(s.get('rmse_24h') or 0, 2)} puntos"
                    texto = {"sincronizado": f"{z['nombre']}: el gemelo sigue a la sonda ({error}).",
                             "desviado": f"{z['nombre']}: el gemelo se ha desviado de la finca ({error}, sesgo "
                                         f"{_fmt(s.get('sesgo_24h') or 0, 2)}). Ajusta el modelo en «Sensores».",
                             "sin_datos": f"{z['nombre']}: la sonda no envía lecturas desde hace {s.get('ultima_lectura_h', '?')} h; "
                                          "el gemelo sigue solo con el modelo."}[s["estado"]]
                    self.evento(finca, "salud", texto, "info" if s["estado"] == "sincronizado" else "aviso", z["id"], {"estado": s["estado"]}, db=db)
            memoria["salud"] = salud_act
            # Órdenes: el plan de las próximas horas.
            self.replanificar(db, finca, plan(resultado, reloj()), alertas, g["modo"], memoria)
            ahora = _iso(reloj())
            db.execute("UPDATE gemelos SET ultimo_ciclo=?, motivo=?, ultimo=?, error=NULL, memoria=? WHERE finca=?",
                       (ahora, motivo, json.dumps(resultado, ensure_ascii=False, allow_nan=False), json.dumps(memoria, ensure_ascii=False), finca))
        return self.resumen(finca)

    def ciclo(self, finca, motivo="periodico"):
        """Un ciclo completo con la finca guardada: clima, lecturas, gemelo, alertas y `procesar`. Devuelve el resultado."""
        g = self._fila(finca)
        if not g or not g["activo"]:
            return None
        proyecto = self.repo.leer_finca(finca)
        try:
            if not proyecto:
                raise ValueError("La finca ya no existe")
            r = gemelo.finca(proyecto, None, g["caudales"], lecturas=lambda desde, hasta: self.repo.lecturas(finca, desde, hasta))
            r["alertas"] = alertas_mod.evaluar(r, g["presiones"])
            r.update(id=str(uuid.uuid4()), version=VERSION, gemelo=True, producido_utc=datetime.now(timezone.utc).isoformat(),
                     ciclo=motivo, proyecto={"id": finca, "revision": proyecto.get("revision"), "nombre": proyecto.get("nombre")})
        except Exception as error:  # el ciclo de fondo no se detiene: deja el error a la vista
            texto = str(error) or error.__class__.__name__
            with self.repo.connect() as db:
                if g.get("error") != texto:
                    self.evento(finca, "error", f"El ciclo del gemelo no ha podido completarse: {texto}", "aviso", db=db)
                db.execute("UPDATE gemelos SET error=?, ultimo_ciclo=?, motivo=? WHERE finca=?", (texto, _iso(reloj()), motivo, finca))
            return None
        r["operacion"] = self.procesar(finca, r, motivo)
        return r

    # ---------- Vista ----------
    def resumen(self, finca):
        """Lo esencial para «Hoy en tu finca»: nivel, modo, último ciclo y órdenes pendientes."""
        g = self._fila(finca)
        if not g:
            return {"activo": False, "nivel": nivel(self.equipos(finca), False)}
        with self.repo.connect() as db:
            vivas = self._ordenes(db, finca, ABIERTAS + EN_EQUIPO)
        proxima = next((o for o in vivas if o["estado"] in ("aprobada",) + EN_EQUIPO), None)
        return {"activo": g["activo"], "modo": g["modo"], "nivel": nivel(self.equipos(finca), g["activo"]),
                "ultimo_ciclo": g["ultimo_ciclo"], "error": g["error"],
                "por_decidir": sum(o["estado"] in ("propuesta", "retenida") for o in vivas),
                "proxima": {k: proxima[k] for k in ("zona_nombre", "inicio", "minutos", "estado")} if proxima else None}

    def estado(self, finca, eventos=None):
        """Todo el gemelo en marcha de una finca, para la pestaña «En marcha»."""
        g = self._fila(finca) or {"activo": False, "modo": "asesor", "ultimo_ciclo": None, "motivo": None, "error": None}
        equipos = self.equipos(finca)
        ultimo = self.ultimo(finca) if g.get("ultimo_ciclo") else None
        zonas = [{"zona_id": z["id"], "zona": z["nombre"], **(z.get("salud") or {})} for z in (ultimo or {}).get("zonas", [])]
        return {"finca": finca, "activo": g["activo"], "modo": g["modo"], "modos": MODOS, "periodo_min": OPERACION["periodo_min"],
                "horizonte_h": OPERACION["horizonte_h"], "nivel": nivel(equipos, g["activo"]),
                "ciclo": {"ts": g.get("ultimo_ciclo"), "motivo": g.get("motivo"), "error": g.get("error"),
                          "resultado": (ultimo or {}).get("producido_utc")},
                "salud": {**((ultimo or {}).get("salud") or {"estado": "sin_ciclo"}), "zonas": zonas},
                "equipos": equipos, "ordenes": self.ordenes(finca), "eventos": self.eventos(finca, eventos),
                "ahora": _iso(reloj())}


class Servicio(threading.Thread):
    """Servicio de fondo: ciclo de cada gemelo en marcha cada `periodo_min` y en cuanto llegan lecturas de un equipo."""

    def __init__(self, operacion, registrar=None, periodo_min=None, espera_s=30):
        super().__init__(daemon=True, name="gemelo-ciclo")
        self.op = operacion
        self.registrar = registrar or (lambda texto: None)
        self.periodo = timedelta(minutes=OPERACION["periodo_min"] if periodo_min is None else periodo_min)
        self.espera_s = espera_s
        self.aviso = threading.Event()
        self.parada = threading.Event()
        self.pendientes = set()
        operacion.despertar = self.despertar

    def despertar(self, finca=None):
        if finca:
            self.pendientes.add(finca)
        self.aviso.set()

    def parar(self):
        self.parada.set()
        self.aviso.set()

    def una_vuelta(self):
        """Ciclo de los gemelos que lo necesitan. Devuelve las fincas recalculadas."""
        hechas = []
        for finca in self.op.activos():
            g = self.op._fila(finca)
            ultimo = _dt(g["ultimo_ciclo"]) if g else None
            pendiente = finca in self.pendientes
            if pendiente or ultimo is None or reloj() - ultimo >= self.periodo:
                self.pendientes.discard(finca)
                try:
                    self.op.ciclo(finca, "lecturas" if pendiente else "periodico")
                    hechas.append(finca)
                except Exception as error:  # nunca debe parar el servicio
                    self.registrar(f"Ciclo del gemelo {finca}: {error!r}")
        return hechas

    def run(self):
        while not self.parada.is_set():
            self.aviso.wait(self.espera_s)
            self.aviso.clear()
            if self.parada.is_set():
                break
            # Las lecturas suelen llegar en ráfagas: se espera un instante a que termine la ráfaga.
            if self.pendientes:
                self.parada.wait(1.0)
            self.una_vuelta()
