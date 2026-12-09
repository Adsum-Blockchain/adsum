"""
    File              : equipo.py
    Location          : marco/
    Function          : Describe el equipo donde corre la suite
    Description       : El reporte empieza diciendo en qué máquina se
                        tomaron los tiempos: procesador, velocidad, núcleos,
                        memoria, disco y sistema. Todo se lee de /proc y
                        /sys; lo que no se pueda leer se dice, no se inventa.
    Dependencias      : 
    Dependencias ext. : NINGUNA
    Version           : 2.3.0
    Creation Date     : 2026-11-10
    Author            : Andrés Riascos
    Modified by       : 

    Propiedad intelectual protegida.
"""

import os
import platform
import shutil


def _leer(ruta):
    try:
        with open(ruta, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def _campo(texto, clave):
    for linea in texto.splitlines():
        if linea.startswith(clave):
            return linea.split(':', 1)[1].strip()
    return ''


def _gb(octetos):
    return f"{octetos / 2**30:.1f}".replace('.', ',') + ' GB'


def procesador():
    info = _leer('/proc/cpuinfo')
    modelo = _campo(info, 'model name') or platform.processor() or 'desconocido'
    partes = [modelo]
    maxima = _leer('/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq').strip()
    if maxima:
        partes.append('hasta ' + f"{int(maxima) / 1e6:.2f}".replace('.', ',') + ' GHz')
    partes.append(f"{os.cpu_count()} núcleos")
    return ' · '.join(partes)


def memoria():
    kb = _campo(_leer('/proc/meminfo'), 'MemTotal').split()
    return _gb(int(kb[0]) * 1024) if kb else 'no informada'


def disco(ruta):
    """El disco donde se compila y se ejecuta: dispositivo, tipo, sistema de archivos y tamaño."""
    ruta = os.path.realpath(ruta)
    mejor = ('', '', '')
    for linea in _leer('/proc/mounts').splitlines():
        partes = linea.split()
        if len(partes) < 3:
            continue
        punto = partes[1]
        if (ruta == punto or ruta.startswith(punto.rstrip('/') + '/')) and len(punto) >= len(mejor[1]):
            mejor = (partes[0], punto, partes[2])
    dispositivo, _, sistema = mejor
    nombre = os.path.basename(dispositivo)
    tipo = ''
    for base in (nombre, nombre.rstrip('0123456789'), nombre.rstrip('0123456789').rstrip('p')):
        rot = _leer(f'/sys/block/{base}/queue/rotational').strip()
        if rot:
            modelo = _leer(f'/sys/block/{base}/device/model').strip()
            tipo = ('giratorio' if rot == '1' else 'estado sólido') + (f' {modelo}' if modelo else '')
            break
    total = shutil.disk_usage(ruta).total
    return ' · '.join(p for p in (dispositivo or 'dispositivo no informado', tipo, sistema, _gb(total)) if p)


def sistema():
    return f"{platform.system()} {platform.release()} · {platform.machine()}"
