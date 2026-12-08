"""Finca simulada: un equipo de campo que hace de finca real para probar el gemelo en bucle cerrado.

Se comporta como el controlador de una finca conectada al gemelo y solo habla con él por la API de equipos, con su
clave (`Authorization: Bearer …`), como lo haría un equipo de verdad:

- `GET /api/equipo/config`: sus zonas (superficie y caudal) y la ubicación de la finca;
- `POST /api/equipo/lecturas`: las horas completas que no ha enviado aún, con la sonda de humedad y el caudalímetro
  (litros y caudal) de cada zona y el pluviómetro;
- `GET /api/equipo/ordenes`: la lista vigente de órdenes de riego. Abre la electroválvula de cada zona a su hora y
  durante sus minutos; si una orden desaparece de la lista (anulada), la cancela;
- `POST /api/equipo/ordenes/<id>`: informa de cada orden en curso y ejecutada, con los litros que han pasado.

Por dentro, la «realidad» es otro balance FAO-56 que no coincide con el del gemelo: el cultivo consume un 15 % menos,
el suelo drena más despacio (τ = 12 h), el agua moja un 25 % menos de superficie y la sonda marca 1 punto de más.
Los sensores tienen ruido y hay dos averías: los goteros de la segunda zona están atascados (dan el 72 % del caudal) y
en la primera salió agua con la válvula cerrada la noche antes de conectarse. El clima es el real de Open-Meteo, con un
10 % más de lluvia en el pluviómetro.

Antes de conectarse, la finca regaba con su propio programador (cuando el suelo perdía unos 4 mm): al arrancar envía
esos días de historial. Desde que se conecta, solo riega con las órdenes del gemelo.

Uso desde una consola, con el gemelo abierto y la clave de un equipo dado de alta en la pestaña «En marcha»:

    python campo_virtual.py --clave gdr_… [--url http://127.0.0.1:8765] [--dias 10] [--cada 20]
"""
import argparse
from datetime import datetime, timedelta
import json
import random
import threading
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zlib

import balance_hidrico as bh
import clima
import gemelo
import sensores

CONSUMO = 0.85        # el cultivo de verdad consume un 15 % menos que el de las tablas
TAU_H = 12.0          # y el suelo drena más despacio
MOJADA = 0.75         # el agua moja un 25 % menos de superficie
SESGO_SONDA = 1.0     # la sonda marca 1 punto de más
LLUVIA = 1.1          # el pluviómetro recoge un 10 % más que Open-Meteo
ATASCO = 0.72         # la segunda zona recibe el 72 % del caudal
PROGRAMADOR_MM = 4.0  # antes de conectarse, la finca regaba al perder unos 4 mm


class ErrorEquipo(RuntimeError):
    pass


class CampoVirtual:
    def __init__(self, url, clave, dias=10, cada_s=20, registrar=None):
        self.url = url.rstrip("/")
        self.clave = clave
        self.dias = max(1, min(13, int(dias)))
        self.cada_s = cada_s
        self.registrar = registrar or (lambda texto: None)
        self.parada = threading.Event()
        self.hilo = None
        self.config = None
        self.conexion = None       # hora (etiqueta) desde la que solo riega con las órdenes del gemelo
        self.enviado_hasta = None  # última hora (etiqueta) enviada
        self.ordenes = {}
        self.estado = "parada"
        self.error = None
        self.lecturas = 0

    # ---------- API de equipos ----------
    def pedir(self, metodo, ruta, datos=None):
        raw = json.dumps(datos).encode() if datos is not None else None
        cabeceras = {"Authorization": "Bearer " + self.clave}
        if raw is not None:
            cabeceras["Content-Type"] = "application/json"
        try:
            with urlopen(Request(self.url + ruta, data=raw, method=metodo, headers=cabeceras), timeout=60) as r:
                return json.loads(r.read())
        except HTTPError as error:
            try:
                texto = json.loads(error.read()).get("error")
            except ValueError:
                texto = None
            raise ErrorEquipo(f"{metodo} {ruta}: {error.code} {texto or error.reason}") from None
        except URLError as error:
            raise ErrorEquipo(f"No se puede conectar con el gemelo en {self.url}: {error.reason}") from None

    def configurar(self):
        self.config = self.pedir("GET", "/api/equipo/config")
        if not self.config.get("zonas"):
            raise ErrorEquipo("La finca no tiene zonas de cultivo con superficie")
        if not self.config.get("ubicacion"):
            raise ErrorEquipo("La finca no tiene ubicación: el gemelo y la finca simulada la necesitan para el clima")
        return self.config

    # ---------- La «realidad» ----------
    def _zonas(self, horas):
        """Cada zona de verdad: parámetros FAO-56, superficie mojada y caudal reales."""
        salida = []
        for k, z in enumerate(self.config["zonas"]):
            agr = {c: v for c, v in (z.get("agronomia") or {}).items()
                   if c not in ("factor_et0", "tau_drenaje_h", "sesgo_sonda", "calibrada", "gemelo")}
            if (z.get("agronomia") or {}).get("calibrada"):
                agr.pop("superficie_mojada_m2", None)  # la del ajuste es la que aprendió el gemelo, no la de la finca
            nodo = {"id": z["id"], "nombre": z["nombre"], "tipo": "zona", "cultivo": z.get("cultivo"), "agronomia": agr,
                    "superficie_m2": z.get("superficie_m2")}
            _, p = gemelo.parametros_zona(nodo, horas)
            p = dict(p, factor_et0=p["factor_et0"] * CONSUMO, tau_drenaje_h=TAU_H, sincronizacion="nunca", sesgo_sonda=0.0)
            area = gemelo.area_riego(nodo) * MOJADA
            q_l_h = float(z.get("caudal_m3h") or 1.0) * 1000 * (ATASCO if k == 1 else 1.0)
            salida.append({"id": z["id"], "p": p, "area": max(0.1, area), "q_l_h": q_l_h, "fuga": k == 0 and len(self.config["zonas"]) > 1})
        return salida

    def _litros_ordenes(self, zona_id, etiqueta, ahora):
        """Litros que las órdenes del gemelo han hecho pasar por una zona en la hora (etiqueta − 1 h, etiqueta]."""
        fin_hora = datetime.fromisoformat(etiqueta)
        ini_hora = fin_hora - timedelta(hours=1)
        total = 0.0
        for o in self.ordenes.values():
            if o["zona"] != zona_id or o["estado"] not in ("en_curso", "ejecutada", "cancelada"):
                continue
            desde = max(ini_hora, o["inicio_real"] or o["inicio"])
            hasta = min(fin_hora, o["fin"], o.get("corte") or o["fin"], ahora)
            if hasta > desde:
                total += o["q_l_h"] * (hasta - desde).total_seconds() / 3600
        return total

    def paso(self, ahora=None):
        """Una vuelta del equipo: recoge órdenes, las ejecuta, simula la finca hasta la última hora completa y envía lecturas."""
        ahora = (ahora or datetime.now()).replace(microsecond=0)
        if self.config is None:
            self.configurar()
        u = self.config["ubicacion"]
        meteo = clima.prevision(u["lat"], u["lon"], 14, 7)
        horas = [h["ts"][:16] for h in meteo["horas"]]
        etiqueta = ahora.replace(minute=0, second=0).strftime("%Y-%m-%dT%H:%M")  # la última hora completa
        if etiqueta not in horas:
            raise ErrorEquipo("La hora del equipo queda fuera del clima disponible")
        fin = horas.index(etiqueta)
        if self.conexion is None:
            self.conexion = etiqueta
        inicio = max(0, horas.index(self.conexion) - 24 * self.dias + 1)
        zonas = self._zonas(horas)
        # 1) Órdenes vigentes: las nuevas se apuntan; las que ya no están, se cancelan.
        lista = self.pedir("GET", "/api/equipo/ordenes")["ordenes"]
        vigentes = {o["id"] for o in lista}
        caudal = {z["id"]: z["q_l_h"] for z in zonas}
        for o in lista:
            if o["id"] not in self.ordenes:
                ini = datetime.fromisoformat(o["inicio"])
                self.ordenes[o["id"]] = {"id": o["id"], "zona": o["zona"], "inicio": ini, "inicio_real": None,
                                         "fin": ini + timedelta(minutes=o["minutos"]), "minutos": o["minutos"],
                                         "q_l_h": caudal.get(o["zona"], 0.0), "estado": "pendiente"}
        for o in self.ordenes.values():
            if o["estado"] in ("pendiente", "en_curso") and o["id"] not in vigentes:
                o["estado"], o["corte"] = "cancelada", ahora
        # 2) Electroválvulas: abrir a su hora, cerrar al acabar e informar al gemelo.
        for o in self.ordenes.values():
            if o["estado"] == "pendiente" and ahora >= o["inicio"]:
                if ahora > o["fin"] + timedelta(minutes=10):
                    o["estado"] = "fallida"
                    self.pedir("POST", f"/api/equipo/ordenes/{o['id']}", {"estado": "fallida", "nota": "No se pudo regar a su hora: el equipo estaba desconectado."})
                    continue
                o["estado"], o["inicio_real"] = "en_curso", max(o["inicio"], ahora - timedelta(seconds=self.cada_s))
                o["fin"] = o["inicio_real"] + timedelta(minutes=o["minutos"])
                self.pedir("POST", f"/api/equipo/ordenes/{o['id']}", {"estado": "en_curso", "inicio": o["inicio_real"].isoformat(timespec="minutes")})
            if o["estado"] == "en_curso" and ahora >= o["fin"]:
                o["estado"] = "ejecutada"
                litros = o["q_l_h"] * o["minutos"] / 60
                self.pedir("POST", f"/api/equipo/ordenes/{o['id']}", {"estado": "ejecutada", "litros": round(litros, 1),
                                                                     "inicio": o["inicio_real"].isoformat(timespec="minutes"),
                                                                     "fin": o["fin"].isoformat(timespec="minutes")})
        # 3) La finca de verdad hasta la última hora completa y las lecturas que faltan por enviar.
        desde = inicio if self.enviado_hasta is None else horas.index(self.enviado_hasta) + 1
        if desde > fin:
            return 0
        clima_real = [dict(h, lluvia_mm=(h.get("lluvia_mm") or 0.0) * LLUVIA) for h in meteo["horas"]]
        tramo = horas[inicio:fin + 1]
        cinco = next((k for k in range(horas.index(self.conexion), -1, -1) if horas[k][11:13] == "05"), None)
        noche = set(horas[k] for k in range(cinco - 4, cinco)) if cinco is not None and cinco >= 4 else set()
        filas = []
        for z in zonas:
            riego = [None if t <= self.conexion else self._litros_ordenes(z["id"], t, ahora) / z["area"] for t in tramo]
            raw = z["p"]["p"] * bh.capacidad(z["p"])[0]
            umbral = max(0.05, min(0.4, PROGRAMADOR_MM / raw)) if raw > 0 else 0.4
            pasos = bh.simular(tramo, clima_real, riego, None, None, z["p"],
                               programa={"mm_h": z["q_l_h"] / z["area"], "ventana": gemelo.VENTANA_RIEGO, "umbral": umbral})["pasos"]
            for j in range(desde - inicio, len(tramo)):
                t, x = tramo[j], pasos[j]
                rng = random.Random(zlib.crc32(f"{z['id']}|{t}".encode()))
                litros = x["riego"] * z["area"] * (1 + rng.gauss(0, 0.02)) if x["riego"] > 0 else 0.0
                fuga = 18 + 4 * rng.random() if z["fuga"] and t in noche else 0.0
                q = z["q_l_h"] * (1 + rng.gauss(0, 0.01)) if x["riego"] > 0 else fuga
                filas.append({"ts": t, "zona": z["id"], "humedad": round(x["sim"] + SESGO_SONDA + rng.gauss(0, 0.25), 1),
                              "litros": round(max(0.0, litros + fuga), 1), "caudal": round(max(0.0, q), 1)})
        for j in range(desde - inicio, len(tramo)):
            filas.append({"ts": tramo[j], "lluvia": round(clima_real[inicio + j]["lluvia_mm"], 2)})
        r = self.pedir("POST", "/api/equipo/lecturas", {"lecturas": filas})
        self.enviado_hasta = horas[fin]
        self.lecturas += r.get("guardadas", 0)
        return r.get("guardadas", 0)

    # ---------- En marcha ----------
    def ejecutar(self):
        self.estado = "en_marcha"
        while not self.parada.is_set():
            try:
                self.paso()
                self.error = None
            except Exception as error:  # el equipo sigue intentándolo, como uno de verdad
                self.error = str(error)
                self.registrar(f"Finca simulada: {error}")
            self.parada.wait(self.cada_s)
        self.estado = "parada"

    def en_marcha(self):
        self.hilo = threading.Thread(target=self.ejecutar, daemon=True, name="finca-simulada")
        self.hilo.start()
        return self.hilo

    def parar(self):
        self.parada.set()

    def info(self):
        return {"estado": self.estado, "error": self.error, "lecturas": self.lecturas, "hasta": self.enviado_hasta,
                "conexion": self.conexion, "ordenes": {e: sum(o["estado"] == e for o in self.ordenes.values())
                                                       for e in ("pendiente", "en_curso", "ejecutada", "cancelada", "fallida")}}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Finca simulada conectada al gemelo de riego por la API de equipos.")
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--clave", required=True, help="clave del equipo (pestaña «En marcha» → «Añadir equipo»)")
    parser.add_argument("--dias", type=int, default=10, help="días de historial que envía al conectarse")
    parser.add_argument("--cada", type=float, default=20, help="segundos entre vueltas")
    args = parser.parse_args(argv)
    campo = CampoVirtual(args.url, args.clave, args.dias, args.cada, registrar=lambda t: print(t, flush=True))
    print(f"Finca simulada conectada a {args.url}. Pulsa Ctrl+C para pararla.", flush=True)
    try:
        while True:
            n = campo.paso()
            info = campo.info()
            print(f"{datetime.now():%H:%M:%S} · {n} lecturas enviadas · órdenes {info['ordenes']}", flush=True)
            campo.parada.wait(args.cada)
    except KeyboardInterrupt:
        print("Finca simulada parada.", flush=True)
    except ErrorEquipo as error:
        raise SystemExit(str(error))


if __name__ == "__main__":
    main()
