"""Servidor local del gemelo de riego: diseño de fincas, EPANET, laboratorio FAO-56 y registro."""
from datetime import datetime, timezone
from contextlib import contextmanager, closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import sys
import threading
import traceback
from urllib.parse import parse_qs, unquote, urlsplit
import uuid

from configuracion import CONFIGURACION, VERSION

ROOT = Path(__file__).resolve().parent
ESTADO_SERVIDOR = ROOT / "datos" / "servidor.json"


def huella_codigo(root=ROOT):
    """Huella del código (Python, páginas, scripts y estilos) y de la configuración: cambia si se edita alguno.

    El arranque la usa para saber si el servidor abierto es este mismo código, y el aviso de versión del
    navegador (aviso_version.js) para detectar una página que se quedó abierta con archivos de otra versión."""
    h = hashlib.sha1()
    archivos = [f for patron in ("*.py", "*.js", "*.html", "*.css") for f in root.glob(patron)]
    for f in sorted(archivos) + [root / "configuracion_riego.json"]:
        try:
            st = f.stat()
        except OSError:
            continue
        h.update(f"{f.name}:{st.st_size}:{int(st.st_mtime)}".encode())
    return h.hexdigest()[:16]


HUELLA = huella_codigo()

# Mensajes de Python en inglés que no deben llegar tal cual a la interfaz.
_MENSAJES_PYTHON = ("invalid literal", "could not convert", "Expecting ", "math domain", "not enough values",
                    "too many values", "list index", "unsupported operand", "object has no attribute", "is not subscriptable")


def tipo_resultado(resultado):
    if resultado.get("ensayo"):
        return "ensayo"
    if resultado.get("gemelo"):
        return "gemelo"
    return "hidraulica"


class Repositorio:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS ejecuciones (id TEXT PRIMARY KEY, creado TEXT, peticion TEXT, resultado TEXT, tipo TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS fincas (id TEXT PRIMARY KEY, nombre TEXT, revision INTEGER, actualizado TEXT, proyecto TEXT, eliminada INTEGER DEFAULT 0)")
            db.execute("CREATE TABLE IF NOT EXISTS revisiones_finca (id TEXT, revision INTEGER, creado TEXT, proyecto TEXT, PRIMARY KEY(id,revision))")
            # Lecturas de campo (0.17): una fila por sensor y marca de tiempo; reenviar la misma lectura la sustituye.
            # Desde la 0.19 cada una guarda su calidad V/Q/K y la hora UTC a la que llegó (`recibido`).
            db.execute("""CREATE TABLE IF NOT EXISTS lecturas (finca TEXT, zona TEXT, tipo TEXT, ts TEXT, valor REAL, origen TEXT,
                          q INTEGER DEFAULT 0, k INTEGER DEFAULT 0, recibido TEXT, PRIMARY KEY(finca, zona, tipo, ts))""")
            columnas = {r[1] for r in db.execute("PRAGMA table_info(lecturas)")}
            for col, tipo in (("q", "INTEGER DEFAULT 0"), ("k", "INTEGER DEFAULT 0"), ("recibido", "TEXT")):
                if col not in columnas:
                    db.execute(f"ALTER TABLE lecturas ADD COLUMN {col} {tipo}")
            # Bases de datos de versiones anteriores: columnas añadidas en la 0.14.
            if "eliminada" not in {r[1] for r in db.execute("PRAGMA table_info(fincas)")}:
                db.execute("ALTER TABLE fincas ADD COLUMN eliminada INTEGER DEFAULT 0")
            if "tipo" not in {r[1] for r in db.execute("PRAGMA table_info(ejecuciones)")}:
                db.execute("ALTER TABLE ejecuciones ADD COLUMN tipo TEXT")
                db.execute("""UPDATE ejecuciones SET tipo=CASE
                    WHEN json_extract(resultado,'$.ensayo') IS NOT NULL THEN 'ensayo'
                    WHEN json_extract(resultado,'$.gemelo') IS NOT NULL THEN 'gemelo'
                    WHEN json_extract(resultado,'$.modos') IS NOT NULL THEN 'prototipo'
                    ELSE 'hidraulica' END""")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=30)) as db:
            with db:
                yield db

    def guardar(self, ident, peticion, resultado):
        with self.connect() as db:
            db.execute("INSERT INTO ejecuciones (id,creado,peticion,resultado,tipo) VALUES (?,?,?,?,?)",
                       (ident, datetime.now(timezone.utc).isoformat(), json.dumps(peticion),
                        json.dumps(resultado, ensure_ascii=False, allow_nan=False), tipo_resultado(resultado)))

    def leer(self, ident):
        with self.connect() as db:
            row = db.execute("SELECT resultado FROM ejecuciones WHERE id=?", (ident,)).fetchone()
        return json.loads(row[0]) if row else None

    def listar(self):
        with self.connect() as db:
            rows = db.execute("SELECT id,creado,tipo FROM ejecuciones ORDER BY creado DESC LIMIT 50").fetchall()
        return [{"id": r[0], "creado": r[1], "tipo": r[2]} for r in rows]

    def copia(self, destino):
        with self.connect() as source, closing(sqlite3.connect(destino)) as target:
            source.backup(target)

    def listar_fincas(self, sistema=None, detalle=False):
        columnas = ["id", "nombre", "revision", "actualizado"]
        campos = ", ".join(columnas)
        if detalle:
            campos += """, json_extract(proyecto,'$.superficie_m2'),
                          json_extract(proyecto,'$.terreno.largo_m'),
                          json_extract(proyecto,'$.terreno.ancho_m')"""
            columnas.extend(["superficie_m2", "largo_m", "ancho_m"])
        sql = f"SELECT {campos} FROM fincas WHERE COALESCE(eliminada,0)=0"
        params = ()
        if sistema is not None:
            sql += " AND COALESCE(json_extract(proyecto,'$.sistema_coordenadas'),'geografico')=?"
            params = (sistema,)
        with self.connect() as db:
            rows = db.execute(sql + " ORDER BY actualizado DESC", params).fetchall()
        return [dict(zip(columnas, row)) for row in rows]

    def miniaturas_fincas(self):
        """Fincas en metros con su modelo ligero y si su revisión actual tiene un cálculo hidráulico."""
        from miniaturas import resumen
        with self.connect() as db:
            rows = db.execute("""SELECT actualizado, proyecto FROM fincas WHERE COALESCE(eliminada,0)=0
                AND json_extract(proyecto,'$.sistema_coordenadas')='local_m' ORDER BY actualizado DESC""").fetchall()
            calculadas = set(db.execute("""SELECT json_extract(peticion,'$.proyecto.id'), json_extract(peticion,'$.proyecto.revision')
                FROM ejecuciones WHERE tipo='hidraulica' AND json_extract(peticion,'$.proyecto.id') IS NOT NULL""").fetchall())
        salida = []
        for actualizado, raw in rows:
            p = json.loads(raw)
            salida.append(resumen(p, actualizado, (p.get("id"), p.get("revision")) in calculadas))
        return salida

    def historial_finca(self, ident):
        with self.connect() as db:
            rows = db.execute("""SELECT id,creado,tipo,json_extract(peticion,'$.proyecto.revision') FROM ejecuciones
                WHERE json_extract(peticion,'$.proyecto.id')=? ORDER BY creado DESC LIMIT 50""", (ident,)).fetchall()
        return [{"id": r[0], "creado": r[1], "tipo": r[2] or "hidraulica", "revision": r[3]} for r in rows]

    def revisiones(self, ident):
        with self.connect() as db:
            return [{"revision": r[0], "creado": r[1]} for r in db.execute("SELECT revision,creado FROM revisiones_finca WHERE id=? ORDER BY revision DESC LIMIT 50", (ident,))]

    def leer_revision(self, ident, revision):
        with self.connect() as db:
            row = db.execute("SELECT proyecto FROM revisiones_finca WHERE id=? AND revision=?", (ident, revision)).fetchone()
        return json.loads(row[0]) if row else None

    def leer_finca(self, ident):
        with self.connect() as db:
            row = db.execute("SELECT proyecto FROM fincas WHERE id=?", (ident,)).fetchone()
        return json.loads(row[0]) if row else None

    def guardar_lecturas(self, finca, filas, origen):
        recibido = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.connect() as db:
            db.executemany("INSERT OR REPLACE INTO lecturas (finca,zona,tipo,ts,valor,origen,q,k,recibido) VALUES (?,?,?,?,?,?,?,?,?)",
                           [(finca, f["zona"], f["tipo"], f["ts"], f["valor"], origen, f.get("q", 0), f.get("k", 0), recibido)
                            for f in filas])
        return len(filas)

    def lecturas(self, finca, desde=None, hasta=None, validas=True, zona=None, tipo=None, limite=None):
        """Lecturas de una finca ordenadas por hora. Por defecto solo las válidas (Q=0 y K=0), que son las que usan
        los modelos; con `validas=False` también las incoherentes, con su Q y K (histórico completo)."""
        sql, params = "SELECT zona,tipo,ts,valor,origen,COALESCE(q,0),COALESCE(k,0),recibido FROM lecturas WHERE finca=?", [finca]
        for cond, valor in (("ts>=?", desde), ("ts<=?", hasta), ("zona=?", zona), ("tipo=?", tipo)):
            if valor is not None and (valor != "" or cond == "zona=?"):  # zona "" es el pluviómetro de la finca
                sql += " AND " + cond
                params.append(valor)
        if validas:
            sql += " AND COALESCE(q,0)=0 AND COALESCE(k,0)=0"
        if limite:  # las `limite` más recientes, en orden de hora
            sql += " ORDER BY ts DESC LIMIT ?"
            params.append(int(limite))
        else:
            sql += " ORDER BY ts"
        with self.connect() as db:
            rows = db.execute(sql, params).fetchall()
        if limite:
            rows.reverse()
        if validas:
            return [{"zona": r[0], "tipo": r[1], "ts": r[2], "valor": r[3], "origen": r[4]} for r in rows]
        return [{"zona": r[0], "tipo": r[1], "ts": r[2], "valor": r[3], "origen": r[4], "q": r[5], "k": r[6], "recibido": r[7]}
                for r in rows]

    def resumen_lecturas(self, finca):
        """Por zona y tipo de sensor: cuántas lecturas, desde y hasta cuándo, la última válida, su origen y cuántas
        llegaron con Q o K distinto de 0 («anomalas»: guardadas, pero los modelos no las usan)."""
        with self.connect() as db:
            rows = db.execute("""SELECT zona, tipo, COUNT(*), MIN(ts), MAX(ts), GROUP_CONCAT(DISTINCT origen),
                (SELECT valor FROM lecturas u WHERE u.finca=l.finca AND u.zona=l.zona AND u.tipo=l.tipo
                   AND COALESCE(u.q,0)=0 AND COALESCE(u.k,0)=0 ORDER BY ts DESC LIMIT 1),
                SUM(CASE WHEN COALESCE(q,0)<>0 OR COALESCE(k,0)<>0 THEN 1 ELSE 0 END)
                FROM lecturas l WHERE finca=? GROUP BY zona, tipo ORDER BY zona, tipo""", (finca,)).fetchall()
        return [{"zona": r[0], "tipo": r[1], "n": r[2], "desde": r[3], "hasta": r[4], "origen": sorted((r[5] or "").split(",")),
                 "ultimo": r[6], "anomalas": r[7] or 0} for r in rows]

    def ultimas_lecturas(self, finca):
        """La última lectura de cada sensor (zona y tipo), sea o no válida, con su Q, K y hora de llegada."""
        with self.connect() as db:
            rows = db.execute("""SELECT zona, tipo, ts, valor, COALESCE(q,0), COALESCE(k,0), recibido, origen FROM lecturas l
                WHERE finca=? AND ts=(SELECT MAX(ts) FROM lecturas u WHERE u.finca=l.finca AND u.zona=l.zona AND u.tipo=l.tipo)""",
                              (finca,)).fetchall()
        return {(r[0], r[1]): {"ts": r[2], "v": r[3], "q": r[4], "k": r[5], "recibido": r[6], "origen": r[7]} for r in rows}

    def borrar_lecturas(self, finca, origen=None):
        with self.connect() as db:
            if origen:
                return db.execute("DELETE FROM lecturas WHERE finca=? AND origen=?", (finca, origen)).rowcount
            return db.execute("DELETE FROM lecturas WHERE finca=?", (finca,)).rowcount

    def eliminar_finca(self, ident):
        """Quita la finca de «Mis fincas». Sus revisiones y cálculos se conservan en la base de datos."""
        with self.connect() as db:
            cambiadas = db.execute("UPDATE fincas SET eliminada=1 WHERE id=? AND COALESCE(eliminada,0)=0", (ident,)).rowcount
        if not cambiadas:
            raise KeyError("Finca no encontrada")

    def guardar_finca(self, proyecto, revision_base=None):
        from finca import validar_proyecto
        p = validar_proyecto(proyecto)
        ident = p.get("id") or str(uuid.uuid4())
        if not isinstance(ident, str) or len(ident) > 80:
            raise ValueError("ID de finca no válido")
        comparable = lambda d: {k: v for k, v in d.items() if k not in ("id", "revision")}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            actual = db.execute("SELECT revision, proyecto, COALESCE(eliminada,0) FROM fincas WHERE id=?", (ident,)).fetchone()
            if actual and revision_base != actual[0]:
                raise ConflictoGuardado("La finca cambió en otra sesión. Recárgala antes de guardar")
            if actual and not actual[2]:
                anterior = json.loads(actual[1])
                if comparable(anterior) == comparable(p):
                    return anterior  # sin cambios: no se crea otra revisión
            p.update(id=ident, revision=(actual[0] + 1 if actual else 1))
            ts = datetime.now(timezone.utc).isoformat()
            raw = json.dumps(p, ensure_ascii=False, allow_nan=False)
            db.execute("INSERT OR REPLACE INTO fincas (id,nombre,revision,actualizado,proyecto,eliminada) VALUES (?,?,?,?,?,0)",
                       (ident, p["nombre"], p["revision"], ts, raw))
            db.execute("INSERT INTO revisiones_finca VALUES (?,?,?,?)", (ident, p["revision"], ts, raw))
        return p


class ConflictoGuardado(ValueError):
    pass


class Rechazo(Exception):
    """Petición rechazada con un código HTTP y un mensaje para la interfaz o el equipo."""

    def __init__(self, codigo, mensaje):
        super().__init__(mensaje)
        self.codigo, self.mensaje = codigo, mensaje


def traducir_error(error):
    """Código HTTP y mensaje en castellano para un error; None como mensaje si es un fallo interno."""
    import clima
    from localizacion import EnlaceNoDisponible
    if isinstance(error, json.JSONDecodeError):
        return 400, "El cuerpo de la petición no es JSON válido"
    if isinstance(error, ConflictoGuardado):
        return 409, str(error)
    if isinstance(error, clima.ClimaNoDisponible):
        return 502, str(error)
    if isinstance(error, EnlaceNoDisponible):
        return 502, str(error)
    if isinstance(error, ImportError):
        return 503, "Faltan dependencias. Abre el gemelo con Iniciar_Gemelo.cmd para instalarlas"
    if isinstance(error, KeyError):
        texto = str(error.args[0]) if error.args else ""
        return (404, texto) if " " in texto else (500, None)  # «Finca no encontrada» frente a una clave interna
    if isinstance(error, Rechazo):
        return error.codigo, error.mensaje
    if isinstance(error, ValueError):
        texto = str(error)
        if not texto or any(m in texto for m in _MENSAJES_PYTHON):
            return 400, "Hay un dato no válido en la petición"
        return 400, texto
    if isinstance(error, TypeError):
        return 400, "La petición no tiene el formato esperado"
    return 500, None


def crear_servidor(host="127.0.0.1", port=8765, db_path=None):
    repo = Repositorio(db_path or os.environ.get("RIEGO_DB", ROOT / "datos" / "ejecuciones.sqlite3"))
    semaphore = threading.BoundedSemaphore(1)
    log_path = repo.path.parent / "servidor.log"
    log_lock = threading.Lock()

    def registrar(texto):
        try:
            with log_lock:
                if log_path.exists() and log_path.stat().st_size > 2_000_000:
                    log_path.replace(log_path.with_suffix(".log.1"))
                with log_path.open("a", encoding="utf-8") as f:
                    f.write(f"{datetime.now().isoformat(timespec='seconds')} {texto}\n")
        except OSError:
            pass

    # Gemelo en marcha (0.18): órdenes, equipos y registro, el ciclo de fondo y las fincas simuladas encendidas.
    import operacion as modulo_operacion
    from operacion import OPERACION, Operacion, Servicio
    operacion = Operacion(repo)
    servicio = Servicio(operacion, registrar)
    campos = {}

    def zonas_finca(proyecto):
        return [(n["id"], str(n.get("nombre") or n["id"])) for n in proyecto.get("nodos", []) if n.get("tipo") == "zona"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            registrar(f"{self.address_string()} {fmt % args}")

        def log_request(self, code="-", size="-"):
            codigo = int(getattr(code, "value", code)) if str(getattr(code, "value", code)).isdigit() else 0
            if codigo >= 400:
                registrar(f"{self.command} {self.path} → {codigo}")
            if codigo == 500:  # los 502/503 (sin red, sin dependencias) ya los explica la interfaz
                print(f"Aviso: {self.command} {urlsplit(self.path).path} respondió con error {codigo} (detalle en {log_path.name}).", file=sys.stderr, flush=True)

        def reply(self, code, data):
            body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Gemelo-Version", VERSION)
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass

        def fallo(self, error):
            code, mensaje = traducir_error(error)
            if mensaje is None or code >= 500:
                registrar(f"Error en {self.command} {self.path}:\n{traceback.format_exc()}")
            if mensaje is None:
                mensaje = f"Error interno del servidor. El detalle está en datos/{log_path.name}"
            self.reply(code, {"error": mensaje})

        def host_permitido(self):
            """Solo se responde a 127.0.0.1/localhost con el puerto propio (evita el «DNS rebinding»)."""
            if self.server.server_address[0] not in ("127.0.0.1", "::1") or os.environ.get("RIEGO_HOSTS_LIBRES") == "1":
                return True
            host = self.headers.get("Host", "")
            nombre = host.rsplit(":", 1)[0] if not host.endswith("]") else host
            return nombre in ("127.0.0.1", "localhost", "[::1]")

        def origen_permitido(self):
            origin = self.headers.get("Origin")
            return not origin or origin == f"http://{self.headers.get('Host')}"

        def enviar(self, code, raw, mime, cabeceras=None):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (cabeceras or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(raw)
            except ConnectionError:
                pass

        def leer_json(self):
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise Rechazo(415, "Se requiere JSON")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if not 0 < length <= 2000000:
                raise Rechazo(413, "Tamaño no permitido")
            peticion = json.loads(self.rfile.read(length))
            if not isinstance(peticion, dict):
                raise ValueError("Petición no válida")
            return peticion

        # ---------- API de equipos de campo (0.18) ----------
        def equipo(self):
            """El equipo de la clave de la petición (`Authorization: Bearer …` o `X-Gemelo-Clave`)."""
            auth = self.headers.get("Authorization", "")
            clave = auth[7:].strip() if auth[:7].lower() == "bearer " else self.headers.get("X-Gemelo-Clave", "").strip()
            eq = operacion.autenticar(clave)
            if not eq:
                raise Rechazo(401, "Clave de equipo no válida o dada de baja")
            return eq

        def _api_equipo(self, metodo, path):
            eq = self.equipo()
            proyecto = repo.leer_finca(eq["finca"])
            if not proyecto:
                raise Rechazo(404, "La finca de este equipo ya no existe")
            if metodo == "GET" and path == "/api/equipo/config":
                import gemelo
                g = operacion._fila(eq["finca"]) or {}
                caudales = g.get("caudales") or {}
                zonas = [{"id": n["id"], "nombre": n.get("nombre") or n["id"], "cultivo": n.get("cultivo"),
                          "agronomia": n.get("agronomia") or {}, "superficie_m2": n.get("superficie_m2"),
                          "caudal_m3h": caudales.get(n["id"]) or n.get("caudal_m3h") or gemelo.ZONA_DEFECTO["caudal_m3h"]}
                         for n in proyecto.get("nodos", []) if n.get("tipo") == "zona"]
                return self.reply(200, {"equipo": {"id": eq["id"], "nombre": eq["nombre"]},
                                        "finca": {"id": eq["finca"], "nombre": proyecto.get("nombre")},
                                        "ubicacion": gemelo.ubicacion_finca(proyecto), "zonas": zonas, "version": VERSION,
                                        "periodo_min": OPERACION["periodo_min"]})
            if metodo == "GET" and path == "/api/equipo/ordenes":
                return self.reply(200, {"ordenes": operacion.entregar(eq), "ahora": datetime.now().isoformat(timespec="seconds")})
            if metodo == "POST" and path == "/api/equipo/lecturas":
                import lecturas
                peticion = self.leer_json()
                datos = peticion["csv"] if peticion.get("csv") is not None else peticion.get("lecturas")
                if not isinstance(datos, (str, list)):
                    raise ValueError("Envía las lecturas en «lecturas» (lista de objetos) o en «csv» (texto)")
                r = lecturas.leer(datos, zonas_finca(proyecto), ahora=modulo_operacion.reloj())
                n = repo.guardar_lecturas(eq["finca"], r["filas"], "simulado" if eq["simulado"] else "equipo")
                if n:
                    operacion.lecturas_recibidas(eq, n, len({f["ts"] for f in r["filas"]}))
                return self.reply(200, {"guardadas": n, "ignoradas": r["ignoradas"], "anomalas": r["anomalas"], "filas": r["total"]})
            orden = re.fullmatch(r"/api/equipo/ordenes/([0-9a-f]{1,40})", path)
            if metodo == "POST" and orden:
                o = operacion.informar(eq, orden.group(1), self.leer_json())
                return self.reply(200, {"id": o["id"], "estado": o["estado"]})
            raise Rechazo(404, "Ruta no encontrada")

        # ---------- Gemelo en marcha de una finca (0.18) ----------
        def estado_gemelo(self, pid, eventos=None):
            e = operacion.estado(pid, eventos)
            campo = campos.get(pid)
            e["finca_simulada"] = campo.info() if campo else None
            return e

        def finca_simulada(self, pid, encender, modo=None):
            """Enciende (o apaga) la finca simulada: un equipo virtual que habla con el gemelo por la API de equipos."""
            anterior = campos.pop(pid, None)
            if anterior:
                anterior.parar()
            for e in operacion.equipos(pid):
                if e["simulado"]:
                    operacion.quitar_equipo(pid, e["id"])
            if not encender:
                return
            import gemelo
            from campo_virtual import CampoVirtual
            proyecto = repo.leer_finca(pid)
            if not gemelo.ubicacion_finca(proyecto):
                raise ValueError("Indica la ubicación de la finca: la finca simulada usa su clima real")
            if not zonas_finca(proyecto):
                raise ValueError("La finca no tiene zonas de cultivo")
            repo.borrar_lecturas(pid, "simulado")
            eq, clave = operacion.nuevo_equipo(pid, "Finca simulada", simulado=True)
            host = self.server.server_address[0]
            host = "127.0.0.1" if host in ("", "0.0.0.0", "::") else f"[{host}]" if ":" in host else host
            campo = CampoVirtual(f"http://{host}:{self.server.server_port}", clave, registrar=registrar)
            campos[pid] = campo
            operacion.evento(pid, "finca_simulada", "Finca simulada encendida: envía sus lecturas por la API de equipos (con 10 días "
                             "de historial) y riega con las órdenes del gemelo.")
            if modo:
                operacion.activar(pid, modo)
            campo.en_marcha()

        def _get_gemelo(self, pid, que, query):
            if not repo.leer_finca(pid):
                raise KeyError("Finca no encontrada")
            if que is None:
                return self.reply(200, self.estado_gemelo(pid, query.get("eventos", [None])[0]))
            if que == "resultado":
                r = operacion.ultimo(pid)
                if not r:
                    return self.reply(404, {"error": "El gemelo de esta finca aún no ha completado ningún ciclo"})
                r["operacion"] = operacion.resumen(pid)
                return self.reply(200, r)
            if que == "eventos":
                import csv
                import io
                salida = io.StringIO()
                w = csv.writer(salida, delimiter=";", lineterminator="\r\n")
                w.writerow(["fecha_hora", "nivel", "tipo", "zona", "texto"])
                for ev in reversed(operacion.eventos(pid, 5000)):
                    w.writerow([ev["ts"], ev["nivel"], ev["tipo"], ev["zona"] or "", ev["texto"]])
                return self.enviar(200, ("﻿" + salida.getvalue()).encode("utf-8"), "text/csv; charset=utf-8",
                                   {"Content-Disposition": f'attachment; filename="registro_gemelo_{pid[:40]}.csv"'})
            raise Rechazo(404, "Ruta no encontrada")

        def _sosa(self, pid):
            from interoperabilidad import sosa
            proyecto = repo.leer_finca(pid)
            if not proyecto:
                raise KeyError("Finca no encontrada")
            resultado = operacion.ultimo(pid)
            if resultado is None:  # sin gemelo en marcha: el último cálculo guardado del gemelo de la finca
                ultimo = next((e for e in repo.historial_finca(pid) if e["tipo"] == "gemelo"), None)
                resultado = repo.leer(ultimo["id"]) if ultimo else None
            doc = sosa(proyecto, repo.resumen_lecturas(pid), resultado, operacion.ordenes(pid, 500))
            raw = json.dumps(doc, ensure_ascii=False, indent=1, allow_nan=False).encode("utf-8")
            return self.enviar(200, raw, "application/ld+json; charset=utf-8",
                               {"Content-Disposition": f'attachment; filename="gemelo_{pid[:40]}_sosa.jsonld"'})

        def _post_gemelo(self, pid):
            if not self.origen_permitido():
                raise Rechazo(403, "Origen no permitido")
            peticion = self.leer_json()
            proyecto = repo.leer_finca(pid)
            if not proyecto:
                raise KeyError("Finca no encontrada")
            accion = peticion.get("accion")
            extra = {}
            if accion == "activar":
                operacion.activar(pid, peticion.get("modo"))
                operacion.guardar_hidraulica(pid, peticion.get("caudales"), peticion.get("presiones"))
            elif accion == "pausar":
                operacion.pausar(pid)
            elif accion == "modo":
                operacion.cambiar_modo(pid, peticion.get("modo"))
            elif accion == "sincronizar":
                g = operacion._fila(pid)
                if not g or not g["activo"]:
                    raise ValueError("Pon el gemelo en marcha para sincronizarlo con la finca")
                if operacion.ciclo(pid, "usuario") is None:
                    raise ValueError(operacion._fila(pid)["error"] or "El ciclo del gemelo no ha podido completarse")
            elif accion == "equipo":
                eq, clave = operacion.nuevo_equipo(pid, peticion.get("nombre"))
                extra = {"equipo": eq, "clave": clave}
            elif accion == "quitar_equipo":
                operacion.quitar_equipo(pid, str(peticion.get("id") or ""))
            elif accion == "finca_simulada":
                modo = peticion.get("modo")
                if modo is not None and modo not in ("asesor", "automatico"):
                    raise ValueError("Modo no válido (asesor o automatico)")
                self.finca_simulada(pid, bool(peticion.get("encender")), modo)
            elif accion == "orden":
                operacion.decidir(pid, str(peticion.get("id") or ""), peticion.get("decision"))
            elif accion == "regar":
                g = operacion._fila(pid) or {}
                o = operacion.regar(pid, proyecto, peticion.get("zona"), peticion.get("minutos"), g.get("caudales"))
                extra = {"orden": o["id"]}
            else:
                raise ValueError("Acción no válida")
            return self.reply(200, {**self.estado_gemelo(pid), **extra})

        def do_GET(self):
            if not self.host_permitido():
                return self.reply(403, {"error": "Dirección no permitida"})
            try:
                self._get()
            except Exception as error:
                self.fallo(error)

        def do_POST(self):
            if not self.host_permitido():
                return self.reply(403, {"error": "Dirección no permitida"})
            try:
                self._post()
            except Exception as error:
                self.fallo(error)

        def do_DELETE(self):
            if not self.host_permitido():
                return self.reply(403, {"error": "Dirección no permitida"})
            try:
                path = unquote(urlsplit(self.path).path)
                parts = path.strip("/").split("/")
                lecturas_ruta = len(parts) == 4 and parts[3] == "lecturas"
                if len(parts) not in (3, 4) or parts[:2] != ["api", "fincas"] or (len(parts) == 4 and not lecturas_ruta):
                    return self.reply(404, {"error": "Ruta no encontrada"})
                if not self.origen_permitido():
                    return self.reply(403, {"error": "Origen no permitido"})
                if lecturas_ruta:
                    from lecturas import ORIGENES
                    origen = parse_qs(urlsplit(self.path).query).get("origen", [None])[0]
                    if origen is not None and origen not in ORIGENES:
                        return self.reply(400, {"error": "Origen de lecturas no reconocido"})
                    return self.reply(200, {"borradas": repo.borrar_lecturas(parts[2], origen), "resumen": repo.resumen_lecturas(parts[2])})
                repo.eliminar_finca(parts[2])
                self.reply(200, {"eliminada": parts[2]})
            except Exception as error:
                self.fallo(error)

        def _get(self):
            path = unquote(urlsplit(self.path).path)
            query = parse_qs(urlsplit(self.path).query)
            if path == "/configuracion_riego.js":
                import balance_hidrico as bh
                agro = {"cultivos": {k: v["nombre"] for k, v in bh.CULTIVOS.items()}, "zr": {k: v["zr"] for k, v in bh.CULTIVOS.items()},
                        "suelos": {k: v["nombre"] for k, v in bh.SUELOS.items()}, "ks_estres": bh.KS_ESTRES}
                body = ("window.RiegoConfig=" + json.dumps({**CONFIGURACION, "agronomia": agro, "huella": HUELLA}, ensure_ascii=False) + ";\n"
                        + (ROOT / "aviso_version.js").read_text(encoding="utf-8")).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(body); return
            if path == "/api/estado":
                return self.reply(200, {"estado": "ok", "version": VERSION, "origen": "simulador", "huella": HUELLA,
                                        "pid": os.getpid(), "carpeta": str(ROOT)})
            if path == "/api/ejecuciones":
                return self.reply(200, {"datos": repo.listar()})
            if path == "/api/fincas":
                sistema = query.get("sistema", [None])[0]
                if sistema not in (None, "local_m", "geografico"):
                    return self.reply(400, {"error": "Sistema de coordenadas no reconocido"})
                return self.reply(200, {"datos": repo.listar_fincas(sistema, detalle=query.get("detalle") == ["1"])})
            if path == "/api/fincas/miniaturas":
                from miniaturas import ejemplos
                return self.reply(200, {"fincas": repo.miniaturas_fincas(), "ejemplos": ejemplos()})
            if path == "/api/finca/ejemplo-local":
                from demo_finca import ejemplo_local
                return self.reply(200, ejemplo_local())
            if path == "/api/finca/plantillas":
                from demo_finca import PLANTILLAS_LOCALES
                return self.reply(200, {"datos": [{"id": k, **v} for k, v in PLANTILLAS_LOCALES.items()]})
            if path == "/api/finca/plantilla-local":
                from demo_finca import plantilla_local
                try:
                    return self.reply(200, plantilla_local(query.get("tipo", [""])[0]))
                except ValueError as error:
                    return self.reply(404, {"error": str(error)})
            if path == "/api/finca/ejemplo":
                from demo_finca import ejemplo_sintetico
                return self.reply(200, ejemplo_sintetico())
            if path == "/api/gemelo/casos":
                from datos_reales import casos
                from gemelo import catalogo
                return self.reply(200, {"casos": casos(), "catalogo": catalogo()})
            if path == "/api/clima":
                import clima
                return self.reply(200, clima.historico(query.get("lat", [""])[0], query.get("lon", [""])[0], query.get("inicio", [""])[0], query.get("fin", [""])[0]))
            if path.startswith("/api/equipo/"):
                return self._api_equipo("GET", path)
            tags = re.fullmatch(r"/api/fincas/([^/]{1,80})/(tags|maqueta)", path)
            if tags and tags.group(2) == "maqueta":
                import estructura_finca
                from hidraulica import CATALOGO
                proyecto = repo.leer_finca(tags.group(1))
                if not proyecto:
                    return self.reply(404, {"error": "Finca no encontrada"})
                return self.reply(200, estructura_finca.estructura(proyecto, equipos=operacion.equipos(tags.group(1)), catalogo_bombas=CATALOGO))
            if tags:
                return self._tags(tags.group(1), query)
            gem = re.fullmatch(r"/api/fincas/([^/]{1,80})/(gemelo(?:/(resultado|eventos))?|sosa)", path)
            if gem:
                return self._sosa(gem.group(1)) if gem.group(2) == "sosa" else self._get_gemelo(gem.group(1), gem.group(3), query)
            if path.startswith("/api/fincas/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4 and parts[3] == "ejecuciones":
                    return self.reply(200, {"datos": repo.historial_finca(parts[2])})
                if len(parts) == 4 and parts[3] == "revisiones":
                    return self.reply(200, {"datos": repo.revisiones(parts[2])})
                if len(parts) == 4 and parts[3] == "lecturas":
                    if not repo.leer_finca(parts[2]):
                        return self.reply(404, {"error": "Finca no encontrada"})
                    return self.reply(200, {"resumen": repo.resumen_lecturas(parts[2])})
                if len(parts) == 5 and parts[3] == "revisiones":
                    try:
                        p = repo.leer_revision(parts[2], int(parts[4]))
                    except ValueError:
                        return self.reply(400, {"error": "Revisión no válida"})
                    return self.reply(200, p) if p else self.reply(404, {"error": "Revisión no encontrada"})
                p = repo.leer_finca(parts[2]) if len(parts) == 3 else None
                return self.reply(200, p) if p else self.reply(404, {"error": "Finca no encontrada"})
            if path == "/api/bombas":
                from hidraulica import CATALOGO
                return self.reply(200, {"datos": CATALOGO})
            if path.startswith("/api/terreno/tiles/"):
                from terreno import tesela_visual
                parts = path.rsplit("/", 3)
                try:
                    z, x, y = int(parts[-3]), int(parts[-2]), int(parts[-1].removesuffix(".webp"))
                except ValueError:
                    return self.reply(400, {"error": "Tesela no válida"})
                try:
                    raw = tesela_visual(z, x, y)
                except ConnectionError:
                    return
                except Exception:
                    return self.reply(502, {"error": "No se pudo descargar la imagen del mapa"})
                self.send_response(200); self.send_header("Content-Type", "image/webp")
                self.send_header("Content-Length", str(len(raw))); self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers(); self.wfile.write(raw); return
            if path.startswith("/api/ejecuciones/"):
                parts = path.strip("/").split("/")
                r = repo.leer(parts[2]) if len(parts) == 3 else None
                return self.reply(200, r) if r else self.reply(404, {"error": "Ejecución no encontrada"})
            static = {"/": "inicio.html", "/inicio.js": "inicio.js", "/inicio.css": "inicio.css", "/finca": "finca.html", "/finca.html": "finca.html", "/geografica": "finca.html",
                      "/terreno_local.js": "terreno_local.js", "/editor_terreno.js": "editor_terreno.js", "/terreno_local.css": "terreno_local.css", "/finca.js": "finca.js", "/finca.css": "finca.css",
                      "/finca_core.js": "finca_core.js", "/finca_mejoras.js": "finca_mejoras.js", "/finca_mejoras.css": "finca_mejoras.css",
                      "/finca_ensayo.js": "finca_ensayo.js", "/gemelo.js": "gemelo.js", "/gemelo.css": "gemelo.css", "/ayuda.js": "ayuda.js",
                      "/gemelo_operacion.js": "gemelo_operacion.js",
                      "/finca_moderno.js": "finca_moderno.js", "/finca_moderno.css": "finca_moderno.css",
                      "/visor_entorno.js": "visor_entorno.js", "/miniaturas_3d.js": "miniaturas_3d.js",
                      "/galeria_fincas.js": "galeria_fincas.js", "/galeria_fincas.css": "galeria_fincas.css",
                      "/visor_finca_3d.js": "visor_finca_3d.js", "/geometria_finca.js": "geometria_finca.js",
                      "/editor_maqueta.js": "editor_maqueta.js",
                      "/vendor/three-bundle-r182.js": "vendor/three-bundle-r182.js",
                      "/vendor/maplibre-gl.js": "vendor/maplibre-gl.js", "/vendor/maplibre-gl.css": "vendor/maplibre-gl.css"}
            if path not in static:
                return self.reply(404, {"error": "Ruta no encontrada"})
            target = ROOT / static[path]
            raw = target.read_bytes()
            if target.suffix == ".html":
                raw = raw.replace(b"__VERSION__", VERSION.encode())
            if target.name == "finca.html":
                if path == "/geografica":
                    raw = raw.replace(b'data-editor="local"', b'data-editor="geografico"')
                else:
                    raw = b"\n".join(line for line in raw.split(b"\n") if b"data-solo-geografico" not in line)
            mime = "text/css" if target.suffix == ".css" else "text/javascript" if target.suffix == ".js" else "text/html"
            self.send_response(200); self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(raw))); self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers(); self.wfile.write(raw)

        def _lecturas(self, finca_id, simular, peticion):
            """Guarda lecturas de campo de una finca (CSV o lista JSON) o, con `simular`, unas de prueba."""
            import lecturas
            proyecto = repo.leer_finca(finca_id)
            if not proyecto:
                raise KeyError("Finca no encontrada")
            if simular:
                import sensores
                filas, info = sensores.simulados(proyecto, peticion.get("caudales"))
                repo.borrar_lecturas(finca_id, "simulado")
                n = repo.guardar_lecturas(finca_id, filas, "simulado")
                return {"guardadas": n, "ignoradas": [], "simulacion": info, "resumen": repo.resumen_lecturas(finca_id)}
            datos = peticion["csv"] if peticion.get("csv") is not None else peticion.get("lecturas")
            if not isinstance(datos, (str, list)):
                raise ValueError("Envía las lecturas en «csv» (texto del archivo) o en «lecturas» (lista de objetos)")
            origen = peticion.get("origen") or ("csv" if isinstance(datos, str) else "equipo")
            if origen not in ("csv", "equipo"):
                raise ValueError("Origen de lecturas no válido (csv o equipo)")
            r = lecturas.leer(datos, zonas_finca(proyecto), ahora=modulo_operacion.reloj())
            n = repo.guardar_lecturas(finca_id, r["filas"], origen)
            return {"guardadas": n, "ignoradas": r["ignoradas"], "anomalas": r["anomalas"], "filas": r["total"],
                    "resumen": repo.resumen_lecturas(finca_id)}

        def _tags(self, finca_id, query):
            """Catálogo de tags de la finca con el último V/Q/K de cada uno o, con ?tag=, su histórico."""
            import lecturas
            proyecto = repo.leer_finca(finca_id)
            if not proyecto:
                return self.reply(404, {"error": "Finca no encontrada"})
            catalogo = lecturas.catalogo(zonas_finca(proyecto))
            pedido = query.get("tag", [None])[0]
            if pedido:
                ficha = next((t for t in catalogo if t["tag"] == pedido and t["sentido"] == "lectura" and t["tipo"] == "FLOAT"), None)
                destino = lecturas._de_tag(pedido) if ficha else None
                if not destino or destino[1] == "contador_l":  # el totalizador se guarda ya convertido en riego.acum
                    return self.reply(404, {"error": "Ese tag no está en el catálogo de la finca o no guarda histórico"})
                try:
                    limite = min(max(int(query.get("limite", ["2000"])[0]), 1), 20000)
                except ValueError:
                    return self.reply(400, {"error": "Límite no válido"})
                filas = repo.lecturas(finca_id, query.get("desde", [None])[0], query.get("hasta", [None])[0], validas=False,
                                      zona=destino[0], tipo=destino[1], limite=limite)
                return self.reply(200, {"tag": pedido, "unidad": ficha["unidad"],
                                        "datos": [{"ts": f["ts"], "v": f["valor"], "q": f["q"], "k": f["k"], "origen": f["origen"],
                                                   "recibido": f["recibido"]} for f in filas]})
            ultimas = repo.ultimas_lecturas(finca_id)
            for t in catalogo:
                destino = lecturas._de_tag(t["tag"]) if t["tipo"] == "FLOAT" else None
                if destino and destino[1] != "contador_l":
                    u = ultimas.get(destino)
                    t["ultimo"] = u or {"ts": None, "v": None, "q": 0, "k": lecturas.K_SIN_INICIAR}
            return self.reply(200, {"finca": finca_id, "nomenclatura": "EQUIPO.magnitud.cualificador (EQUIPO = id de la zona en la "
                                    "maqueta o FINCA)", "codigos_k": lecturas.K, "margen": lecturas.MARGEN, "tags": catalogo})

        def _post(self):
            path = urlsplit(self.path).path
            if path == "/api/apagar":
                # Solo el arranque local (que conoce el token de datos/servidor.json) puede cerrar el servidor.
                token = getattr(self.server, "token", None)
                if not token or self.client_address[0] not in ("127.0.0.1", "::1") or \
                        not secrets.compare_digest(self.headers.get("X-Gemelo-Token", ""), token):
                    return self.reply(403, {"error": "No autorizado"})
                self.reply(200, {"estado": "cerrando", "version": VERSION})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if path.startswith("/api/equipo/"):
                return self._api_equipo("POST", path)
            gem = re.fullmatch(r"/api/fincas/([^/]{1,80})/gemelo", path)
            if gem:
                return self._post_gemelo(unquote(gem.group(1)))
            routes = ("/api/fincas", "/api/finca/copia-local", "/api/finca/validar", "/api/finca/calcular", "/api/elevaciones", "/api/perfil",
                      "/api/localizar", "/api/finca/maqueta", "/api/finca/ensayar", "/api/gemelo/caso", "/api/gemelo/finca", "/api/finca/diseno-basico",
                      "/api/gemelo/calibrar")
            # Lecturas de campo de una finca guardada: subirlas (CSV o JSON de un equipo) o generar unas de prueba.
            lecturas_ruta = re.fullmatch(r"/api/fincas/([^/]{1,80})/lecturas(/simular)?", path)
            if path not in routes and not lecturas_ruta:
                return self.reply(404, {"error": "Ruta no encontrada"})
            if not self.origen_permitido():
                return self.reply(403, {"error": "Origen no permitido"})
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.reply(415, {"error": "Se requiere JSON"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if not 0 < length <= 2000000:
                return self.reply(413, {"error": "Tamaño no permitido"})
            peticion = json.loads(self.rfile.read(length))
            if not isinstance(peticion, dict):
                raise ValueError("Petición no válida")
            if lecturas_ruta:
                return self.reply(200, self._lecturas(unquote(lecturas_ruta.group(1)), bool(lecturas_ruta.group(2)), peticion))
            if path == "/api/gemelo/calibrar":
                import sensores
                from finca import validar_proyecto
                proyecto = validar_proyecto(peticion.get("proyecto"))
                pid = proyecto.get("id")
                if not pid or not repo.leer_finca(pid):
                    raise ValueError("Guarda la finca para ajustar el modelo con sus lecturas")
                return self.reply(200, sensores.calibrar(proyecto, lambda desde, hasta: repo.lecturas(pid, desde, hasta), peticion.get("caudales")))
            if path == "/api/finca/maqueta":
                from maqueta import generar
                return self.reply(200, generar(peticion.get("proyecto"), peticion.get("proveedor", "ign")))
            if path == "/api/localizar":
                from localizacion import localizar
                return self.reply(200, localizar(peticion.get("entrada")))
            if path == "/api/gemelo/caso":
                import gemelo
                try:
                    paso = int(peticion.get("paso", 1))
                except (TypeError, ValueError):
                    raise ValueError("El paso debe ser un número entero de horas")
                return self.reply(200, gemelo.caso(peticion.get("caso"), peticion.get("sector"), peticion.get("parametros"), paso))
            if path == "/api/gemelo/finca":
                import gemelo
                from finca import validar_proyecto
                proyecto = validar_proyecto(peticion.get("proyecto"))
                import alertas
                pid = proyecto.get("id")
                cargar = (lambda desde, hasta: repo.lecturas(pid, desde, hasta)) if pid else None
                r = gemelo.finca(proyecto, peticion.get("parametros"), peticion.get("caudales"), lecturas=cargar)
                presiones = peticion.get("presiones")
                r["alertas"] = alertas.evaluar(r, presiones if isinstance(presiones, dict) else None)
                r.update(id=str(uuid.uuid4()), version=VERSION, gemelo=True, producido_utc=datetime.now(timezone.utc).isoformat())
                repo.guardar(r["id"], {"proyecto": {"id": proyecto.get("id"), "revision": proyecto.get("revision"), "nombre": proyecto.get("nombre")}}, r)
                if pid:
                    # Con el gemelo en marcha, el cálculo de la finca guardada cuenta como un ciclo más (registro y órdenes).
                    g = operacion._fila(pid)
                    guardada = repo.leer_finca(pid) if g and g["activo"] else None
                    if guardada and guardada.get("revision") == proyecto.get("revision"):
                        operacion.guardar_hidraulica(pid, peticion.get("caudales"), presiones)
                        r["operacion"] = operacion.procesar(pid, r, "usuario")
                    else:
                        r["operacion"] = operacion.resumen(pid)
                return self.reply(200, r)
            if path == "/api/finca/copia-local":
                from terreno_local import copia_desde_geografica
                copia, relieve = copia_desde_geografica(peticion.get("proyecto"), peticion.get("bloque_m"))
                return self.reply(200, {"proyecto": copia, "relieve_guardado": relieve})
            if path == "/api/fincas":
                return self.reply(200, repo.guardar_finca(peticion.get("proyecto"), peticion.get("revision_base")))
            if path == "/api/finca/validar":
                from finca import validar_proyecto
                return self.reply(200, validar_proyecto(peticion.get("proyecto")))
            if path == "/api/elevaciones":
                from terreno import consultar
                return self.reply(200, {"datos": consultar(peticion.get("puntos"), peticion.get("proveedor", "ign"))})
            if path == "/api/perfil":
                from terreno import consultar
                from finca import perfil
                samples = perfil(peticion.get("coordenadas", []))
                z = consultar([s["coordenadas"] for s in samples], peticion.get("proveedor", "ign"))
                return self.reply(200, {"datos": [{**s, **h} for s, h in zip(samples, z)]})
            if path == "/api/finca/diseno-basico" and peticion.get("vista_previa"):
                # La vista previa del asistente no ejecuta EPANET: no ocupa el turno de cálculo.
                from asistente_finca import diseno_basico
                return self.reply(200, diseno_basico(peticion))
            if path == "/api/finca/ensayar":
                # El clima se descarga antes de ocupar el turno de cálculo: así una red lenta no bloquea los demás cálculos.
                from riego_finca import precalentar_clima
                precalentar_clima(peticion.get("proyecto"))
            if not semaphore.acquire(blocking=False):
                return self.reply(429, {"error": "Hay otro cálculo en curso. Espera unos segundos y vuelve a intentarlo"})
            try:
                if path == "/api/finca/diseno-basico":
                    from asistente_finca import diseno_basico
                    return self.reply(200, diseno_basico(peticion))
                if path == "/api/finca/calcular":
                    from hidraulica import calcular_red
                    r = calcular_red(peticion.get("proyecto"), peticion.get("bomba_id", CONFIGURACION["bomba_defecto"]), peticion.get("comparar", False))
                    r.update(id=str(uuid.uuid4()), version=VERSION, producido_utc=datetime.now(timezone.utc).isoformat())
                else:
                    from riego_finca import ejecutar
                    r = ejecutar(peticion.get("proyecto"), peticion.get("bomba_id", CONFIGURACION["bomba_defecto"]), peticion.get("opciones"))
                    r.update(version=VERSION)
                repo.guardar(r["id"], peticion, r)
            finally:
                semaphore.release()
            self.reply(200, r)

    class Servidor(ThreadingHTTPServer):
        # En Windows SO_REUSEADDR deja que dos procesos abran el mismo puerto: se pide uso exclusivo.
        allow_reuse_address = os.name != "nt"

        def server_bind(self):
            if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

        def server_close(self):
            servicio.parar()
            for campo in list(campos.values()):
                campo.parar()
            # Se espera a que terminen su vuelta: así nadie sigue usando la base de datos al cerrar.
            for hilo in [servicio] + [c.hilo for c in campos.values()]:
                if hilo is not None and hilo.is_alive() and hilo is not threading.current_thread():
                    hilo.join(15)
            super().server_close()

    server = Servidor((host, port), Handler)
    server.repo = repo
    server.token = None
    server.operacion, server.servicio, server.campos = operacion, servicio, campos
    return server


def iniciar_operacion(server):
    """Arranca el servicio de fondo que mantiene sincronizados los gemelos en marcha."""
    if not server.servicio.is_alive():
        server.servicio.start()


def anunciar(server, ruta=ESTADO_SERVIDOR):
    """Escribe pid, puerto, versión, huella y un token para que el arranque pueda cerrar este servidor."""
    server.token = secrets.token_urlsafe(24)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({"pid": os.getpid(), "puerto": server.server_port, "version": VERSION, "huella": HUELLA,
                                "carpeta": str(ROOT), "token": server.token}), encoding="utf-8")


def retirar_anuncio(server, ruta=ESTADO_SERVIDOR):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if datos.get("pid") == os.getpid():
            ruta.unlink()
    except (OSError, ValueError):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        server = crear_servidor(args.host, args.port)
    except OSError:
        raise SystemExit(f"El puerto {args.port} ya está en uso (¿hay otro gemelo abierto?). Ábrelo con Iniciar_Gemelo.cmd, "
                         "que cierra la versión anterior, o elige otro con --port.")
    anunciar(server)
    iniciar_operacion(server)
    print(f"Gemelo de riego {VERSION}: http://{args.host}:{server.server_port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        retirar_anuncio(server)
