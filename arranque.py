"""Arranque local del gemelo: cierra una versión anterior si sigue abierta, abre el servidor y el navegador."""
import argparse
import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import webbrowser
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from configuracion import VERSION

HOST = "127.0.0.1"
PORT = 8765
ROOT = Path(__file__).resolve().parent
ESTADO_SERVIDOR = ROOT / "datos" / "servidor.json"
_opener = build_opener(ProxyHandler({}))


def estado_servido(port):
    """Lo que dice el gemelo que responde en el puerto (versión, huella, pid, carpeta) o None."""
    try:
        with _opener.open(f"http://{HOST}:{port}/api/estado", timeout=1) as response:
            data = json.loads(response.read(4096))
        if isinstance(data, dict) and data.get("estado") == "ok" and data.get("origen") == "simulador":
            return data
    except (OSError, ValueError):
        pass
    return None


def version_servida(port):
    data = estado_servido(port)
    return data.get("version") if data else None


def es_el_mismo(data, huella):
    return data.get("version") == VERSION and data.get("huella") == huella and \
        os.path.normcase(str(data.get("carpeta") or "")) == os.path.normcase(str(ROOT))


def pid_en_puerto(port):
    """PID del proceso que escucha en el puerto (Windows, con netstat), o None."""
    if os.name != "nt":
        return None
    try:
        salida = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for linea in salida.splitlines():
        partes = linea.split()
        if len(partes) >= 5 and re.fullmatch(rf"(127\.0\.0\.1|0\.0\.0\.0|\[::\]|\[::1\]):{port}", partes[1]) and partes[3].upper() in ("LISTENING", "ESCUCHANDO"):
            return int(partes[4]) if partes[4].isdigit() else None
    return None


def cerrar_anterior(port, data):
    """Pide a la versión que está abierta que se cierre; si es anterior a la 0.14 (sin /api/apagar), termina su proceso."""
    try:
        anuncio = json.loads(ESTADO_SERVIDOR.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        anuncio = {}
    token = anuncio.get("token") if anuncio.get("puerto") == port else None
    libre = False
    if token:
        try:
            request = Request(f"http://{HOST}:{port}/api/apagar", data=b"{}", method="POST",
                              headers={"X-Gemelo-Token": token, "Content-Type": "application/json"})
            with _opener.open(request, timeout=3):
                pass
        except (HTTPError, OSError):
            pass
        libre = esperar_libre(port, 5)
    if not libre:
        pid = data.get("pid") or (anuncio.get("pid") if anuncio.get("puerto") == port else None) or pid_en_puerto(port)
        if pid and int(pid) != os.getpid() and estado_servido(port):
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=15)
                else:
                    os.kill(int(pid), 15)
            except (OSError, subprocess.SubprocessError):
                pass
        libre = esperar_libre(port, 5)
    return libre


def esperar_libre(port, segundos):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if estado_servido(port) is None:
            return True
        time.sleep(0.25)
    return estado_servido(port) is None


def abrir_navegador(url):
    try:
        if webbrowser.open(url, new=2):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"Abre esta dirección en tu navegador: {url}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--puerto", type=int, default=PORT)
    parser.add_argument("--sin-navegador", action="store_true")
    args = parser.parse_args(argv)
    if not 1024 <= args.puerto <= 65535:
        parser.error("El puerto debe estar entre 1024 y 65535.")

    from servidor import HUELLA, anunciar, crear_servidor, iniciar_operacion, retirar_anuncio
    url = f"http://{HOST}:{args.puerto}/"
    activo = estado_servido(args.puerto)
    if activo and es_el_mismo(activo, HUELLA):
        print(f"El gemelo {VERSION} ya está abierto en {url}", flush=True)
        if not args.sin_navegador:
            abrir_navegador(url)
        return 0
    if activo:
        anterior = activo.get("version") or "anterior"
        detalle = "con código distinto" if anterior == VERSION else anterior
        print(f"Hay un gemelo abierto ({detalle}). Se cierra y se abre la versión {VERSION}…", flush=True)
        if not cerrar_anterior(args.puerto, activo):
            print(f"No se pudo cerrar el gemelo que ocupa el puerto {args.puerto}. Cierra su ventana negra y vuelve a abrir Iniciar_Gemelo.cmd.", file=sys.stderr)
            return 1

    server = None
    try:
        server = crear_servidor(HOST, args.puerto)
        anunciar(server)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        iniciar_operacion(server)
        try:
            if version_servida(args.puerto) != VERSION:
                print("El servidor local arrancó, pero no respondió a la comprobación en 127.0.0.1.", file=sys.stderr)
                return 1
            print(f"Gemelo de riego {VERSION} disponible en {url}\nMantén esta ventana abierta mientras lo uses. Para cerrarlo, cierra la ventana o pulsa Ctrl+C.", flush=True)
            if not args.sin_navegador:
                abrir_navegador(url)
            while thread.is_alive():  # join con plazo: así Ctrl+C funciona también en Windows
                thread.join(0.5)
            print("El gemelo se ha cerrado para dar paso a otra versión.", flush=True)
        except KeyboardInterrupt:
            print("\nCerrando el gemelo.", flush=True)
        finally:
            server.shutdown()
        return 0
    except OSError as error:
        if error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) in (10048, 10013):
            print(f"El puerto {args.puerto} está ocupado por otro programa. Ciérralo o ejecuta Iniciar_Gemelo.cmd --puerto 8766.", file=sys.stderr)
        else:
            print(f"No se pudo iniciar el gemelo: {error}", file=sys.stderr)
        return 1
    finally:
        if server is not None:
            server.server_close()
            retirar_anuncio(server)


if __name__ == "__main__":
    raise SystemExit(main())
