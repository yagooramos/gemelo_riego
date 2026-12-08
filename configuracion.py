"""Configuración inicial compartida por Python y el editor servido."""
import json
from pathlib import Path

CONFIGURACION=json.loads((Path(__file__).with_name('configuracion_riego.json')).read_text(encoding='utf-8'))
VERSION=CONFIGURACION['version']
LIMITES=CONFIGURACION['limites']
ESCENARIO_DEFECTO=CONFIGURACION['escenario']
ENSAYO_DEFECTO=CONFIGURACION['ensayo']
BOMBA_DEFECTO=CONFIGURACION['bomba_defecto']
ZONA_DEFECTO=CONFIGURACION['zona_defecto']
ASPECTO_CULTIVO=CONFIGURACION['aspecto_cultivo']
