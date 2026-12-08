"""Copia de seguridad y restauración de la base de datos del gemelo.

La base (SQLite) guarda todo lo que no es código: fincas y sus revisiones, cálculos, lecturas de campo con su
calidad V/Q/K, gemelos en marcha, órdenes, equipos y registro. Es la de la variable RIEGO_DB o, si no está,
datos/ejecuciones.sqlite3.

    python copia_seguridad.py crear [carpeta]       copia en caliente, sin parar el servidor
    python copia_seguridad.py listar [carpeta]      copias disponibles
    python copia_seguridad.py restaurar <archivo>   vuelve a una copia (con el servidor parado)

Las copias van a datos/copias/ (en Docker, dentro del volumen de datos). `crear` usa la API de copia de SQLite,
que da una copia coherente aunque el servidor esté escribiendo, y comprueba su integridad. `restaurar` guarda
antes una copia de la base actual («antes_de_restaurar_…») y se niega si el servidor responde en el puerto.
"""
import argparse
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys
import urllib.request

RAIZ = Path(__file__).resolve().parent


def base():
    return Path(os.environ.get("RIEGO_DB") or RAIZ / "datos" / "ejecuciones.sqlite3")


def carpeta_copias(carpeta=None):
    return Path(carpeta) if carpeta else base().parent / "copias"


def integra(ruta):
    with closing(sqlite3.connect(f"file:{Path(ruta).as_posix()}?mode=ro", uri=True)) as db:
        return db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def _copiar(origen, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(origen)) as src, closing(sqlite3.connect(destino)) as dst:
        src.backup(dst)


def crear(carpeta=None, prefijo="riego"):
    """Copia coherente de la base en `carpeta`; devuelve la ruta. Falla si no hay base o la copia no está íntegra."""
    origen = base()
    if not origen.exists():
        raise FileNotFoundError(f"No hay base de datos en {origen}")
    destino = carpeta_copias(carpeta) / f"{prefijo}_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
    _copiar(origen, destino)
    if not integra(destino):
        destino.unlink(missing_ok=True)
        raise RuntimeError("La copia no ha pasado la comprobación de integridad")
    return destino


def listar(carpeta=None):
    c = carpeta_copias(carpeta)
    return sorted(c.glob("*.sqlite3")) if c.exists() else []


def servidor_abierto(puerto=8765):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/estado", timeout=1)
        return True
    except OSError:
        return False


def restaurar(archivo, puerto=8765):
    """Sustituye la base por la copia `archivo`; antes guarda la actual. Devuelve la ruta de esa copia previa."""
    archivo = Path(archivo)
    if not archivo.exists() or not integra(archivo):
        raise RuntimeError(f"{archivo} no existe o no es una base de datos íntegra")
    if servidor_abierto(puerto):
        raise RuntimeError("El gemelo está abierto: ciérralo (o para el contenedor) antes de restaurar")
    previa = crear(prefijo="antes_de_restaurar") if base().exists() else None
    _copiar(archivo, base())
    return previa


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="orden", required=True)
    c = sub.add_parser("crear")
    c.add_argument("carpeta", nargs="?")
    li = sub.add_parser("listar")
    li.add_argument("carpeta", nargs="?")
    r = sub.add_parser("restaurar")
    r.add_argument("archivo")
    r.add_argument("--puerto", type=int, default=8765)
    a = parser.parse_args(argv)
    try:
        if a.orden == "crear":
            print(f"Copia creada: {crear(a.carpeta)}")
        elif a.orden == "listar":
            for f in listar(a.carpeta):
                print(f"{f}  ({f.stat().st_size / 1e6:.1f} MB)")
        else:
            previa = restaurar(a.archivo, a.puerto)
            print(f"Base restaurada desde {a.archivo}." + (f" La anterior se ha guardado en {previa}." if previa else ""))
    except (OSError, RuntimeError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
