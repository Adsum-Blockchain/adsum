"""
    File              : binario.py
    Location          : marco/
    Function          : Única puerta de la suite hacia el compilador
    Description       : La suite no importa nada de Adsum: le habla al
                        binario que descarga cualquier persona, por su línea
                        de comandos. Aquí se identifica el binario (versión
                        y SHA-256, para que el reporte diga exactamente qué
                        se probó) y se compila un .adsum midiendo el tiempo.
    Dependencias      :
    Dependencias ext. : NINGUNA
    Version           : 2.3.0
    Creation Date     : 2026-11-10
    Author            : Andrés Riascos
    Modified by       : 

    Propiedad intelectual protegida.    
"""

import hashlib
import os
import subprocess
import time

LIMITE_COMPILACION_S = 300


class Adsum:
    def __init__(self, ruta, destino):
        self.ruta = os.path.abspath(ruta)
        self.destino = destino
        if not os.access(self.ruta, os.X_OK):
            raise SystemExit(f"No se puede ejecutar el binario de Adsum: {self.ruta}")

    def version(self):
        r = subprocess.run([self.ruta, '--version'], capture_output=True, text=True, timeout=60)
        return r.stdout.strip() or 'versión no informada'

    def huella(self):
        h = hashlib.sha256()
        with open(self.ruta, 'rb') as f:
            for bloque in iter(lambda: f.read(1 << 20), b''):
                h.update(bloque)
        return h.hexdigest()

    def compilar(self, fuente, ejecutable, carpeta, destino=None):
        """Compila `fuente`. Devuelve (ok, segundos, lo que dijo el compilador)."""
        inicio = time.perf_counter()
        try:
            r = subprocess.run(
                [self.ruta, 'compile', fuente, '-o', ejecutable, '--target', destino or self.destino],
                capture_output=True, text=True, cwd=carpeta, timeout=LIMITE_COMPILACION_S)
        except subprocess.TimeoutExpired:
            return False, time.perf_counter() - inicio, f"el compilador no terminó en {LIMITE_COMPILACION_S} s"
        segundos = time.perf_counter() - inicio
        ok = r.returncode == 0 and os.path.isfile(ejecutable)
        return ok, segundos, r.stdout + r.stderr
