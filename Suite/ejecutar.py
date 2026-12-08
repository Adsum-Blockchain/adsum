"""
    File              : ejecutar.py
    Location          : Suite/
    Function          : Orquestador de la suite de pruebas de Adsum
    Description       : Prueba el binario del compilador, el mismo que
                        descarga cualquier persona, y nada más: compila cada
                        programa de interna/ o externa/ con él, ejecuta el resultado y
                        compara lo que hizo con lo que debía hacer.

                        Cada prueba es VERDE o ROJO; no hay otro estado. El
                        tiempo de cada una se mide y se informa, con el
                        porcentaje del total que ocupa, pero no decide el
                        veredicto.

                        Código de salida: 0 sólo si se ejecutó al menos una
                        prueba y todas salieron en verde.

                        Toda la suite corre en una red propia, sin salir de
                        la máquina, con su propio resolv.conf (marco/dns.py).
                        
    Uso               : python3 ejecutar.py --adsum RUTA_AL_BINARIO
                                            --suite interna|externa
                                            [--dominio NOMBRE]
    Dependencias      : marco.caso, marco.binario, marco.dns, marco.reporte
    Dependencias ext. : NINGUNA (Python 3.9 o posterior, Linux x86-64)
    Version           : 2.3.0
    Creation Date     : 2026-11-10
    Author            : Andrés Riascos
    Modified by       : 

    Propiedad intelectual protegida.    
"""

import argparse
import os
import platform
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)

from marco import caso as pruebas
from marco import dns
from marco.binario import Adsum
from marco.reporte import Reporte


def main():
    parser = argparse.ArgumentParser(description='Suite de pruebas de Adsum')
    parser.add_argument('--adsum', required=True, help='Ruta al binario del compilador')
    parser.add_argument('--suite', required=True, choices=['interna', 'externa'],
                        help='interna: builtins y reglas · externa: programas, dominios, memoria y seguridad')
    parser.add_argument('--dominio', help='Ejecutar sólo un dominio, por su clave (p. ej. CRYPTO_SECURE)')
    parser.add_argument('--destino', default='x86_64_Linux', help='Destino de compilación (por omisión: x86_64_Linux)')
    parser.add_argument('--reporte', default='reporte.txt', help='Archivo donde queda el reporte (por omisión: reporte.txt)')
    args = parser.parse_args()

    if not sys.platform.startswith('linux') or platform.machine() not in ('x86_64', 'AMD64'):
        raise SystemExit(f"Esta suite ejecuta programas x86-64 de Linux y este equipo es "
                         f"{sys.platform} / {platform.machine()}")

    dns.entrar_en_red_propia()

    adsum = Adsum(args.adsum, args.destino)
    dominios, casos = pruebas.cargar(os.path.join(RAIZ, args.suite), args.dominio)
    reporte = Reporte(adsum, tempfile.gettempdir(), sys.stdout.isatty())

    resultados = []
    for clave, nombre in dominios:
        del_dominio = [c for c in casos if c.dominio == clave]
        reporte.dominio(clave, nombre, not del_dominio)
        for c in del_dominio:
            r = pruebas.ejecutar(c, adsum)
            resultados.append(r)
            reporte.prueba(r)

    verde = reporte.cierre(dominios, resultados)
    reporte.guardar(args.reporte)
    sys.exit(0 if verde else 1)


if __name__ == '__main__':
    main()
