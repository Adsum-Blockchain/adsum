"""
    File              : reporte.py
    Location          : marco/
    Function          : El reporte de una corrida, en pantalla y en archivo
    Description       : Empieza diciendo qué binario se probó y en qué
                        equipo. Luego, una línea por prueba: VERDE o ROJO,
                        tiempo de compilación, tiempo de ejecución, memoria
                        pico del programa y qué porcentaje del tiempo total
                        de la suite se llevó. Al final, el mismo desglose
                        por dominio y las pruebas más lentas.

                        El porcentaje de cada prueba sólo se conoce cuando
                        han corrido todas, así que en pantalla las pruebas
                        van saliendo sin él y la tabla completa se escribe
                        al final, en pantalla y en el archivo.
    Dependencias      : marco.equipo
    Dependencias ext. : NINGUNA
    Version           : 2.3.0
    Creation Date     : 2026-11-10
    Author            : Andrés Riascos
    Modified by       : 

    Propiedad intelectual protegida.
"""

import datetime
import sys

from marco import equipo

_VERDE, _ROJO, _FIN = '\033[92m', '\033[91m', '\033[0m'
ANCHO = 100


def _num(valor, decimales):
    return f"{valor:.{decimales}f}".replace('.', ',')


def tiempo(segundos):
    if segundos >= 1:
        return _num(segundos, 2) + ' s'
    return _num(segundos * 1000, 2) + ' ms'


def memoria(kb):
    if not kb:
        return 'sin medir'
    return _num(kb / 1024, 2) + ' MB' if kb >= 1024 else f"{kb} KB"


def porcentaje(parte, total):
    return _num(100 * parte / total, 1) + ' %' if total else '—'


class Reporte:
    def __init__(self, adsum, carpeta_trabajo, a_color):
        self.lineas = []
        self.a_color = a_color
        ahora = datetime.datetime.now().astimezone()
        self.decir('=' * ANCHO)
        self.decir(f"  {adsum.version().upper()} — SUITE DE PRUEBAS")
        self.decir('=' * ANCHO)
        self.decir(f"  Binario    : {adsum.ruta}")
        self.decir(f"  SHA-256    : {adsum.huella()}")
        self.decir(f"  Destino    : {adsum.destino}")
        self.decir(f"  Procesador : {equipo.procesador()}")
        self.decir(f"  Memoria    : {equipo.memoria()}")
        self.decir(f"  Disco      : {equipo.disco(carpeta_trabajo)}")
        self.decir(f"  Sistema    : {equipo.sistema()}")
        self.decir(f"  Fecha      : {ahora.strftime('%Y-%m-%d %H:%M:%S %z')}")
        self.decir('=' * ANCHO)

    def decir(self, linea='', color=None):
        self.lineas.append(linea)
        if color and self.a_color:
            linea = linea.replace('VERDE', f"{_VERDE}VERDE{_FIN}").replace('ROJO', f"{_ROJO}ROJO{_FIN}")
        print(linea)
        sys.stdout.flush()

    def dominio(self, clave, nombre, vacio):
        titulo = f"{clave} — {nombre}"
        self.decir()
        self.decir(f"  {titulo}")
        self.decir(f"  {'-' * len(titulo)}")
        if vacio:
            self.decir("  (sin pruebas todavía)")

    def prueba(self, r):
        estado = 'VERDE' if r.verde else 'ROJO '
        medidas = f"compilar {tiempo(r.compilacion_s):>9} · ejecutar {tiempo(r.ejecucion_s):>10} · {memoria(r.memoria_kb):>9}"
        self.decir(f"  [{estado}] {r.caso.descripcion}", color=True)
        self.decir(f"          {r.caso.nombre}.adsum · {medidas}")
        if not r.verde:
            if r.caso.espec:
                self.decir(f"          regla: {r.caso.espec}")
            for linea in r.motivo.splitlines():
                self.decir(f"          {linea}")

    def cierre(self, dominios, resultados):
        total = sum(r.total_s for r in resultados)
        verdes = sum(r.verde for r in resultados)

        self.decir()
        self.decir('=' * ANCHO)
        self.decir("  TIEMPO POR DOMINIO")
        self.decir('=' * ANCHO)
        self.decir(f"  {'dominio':<16}{'pruebas':>8}{'verdes':>8}{'rojas':>7}{'compilar':>13}{'ejecutar':>13}{'total':>12}{'% del total':>13}")
        for clave, _ in dominios:
            self._fila(clave, [r for r in resultados if r.caso.dominio == clave], total)
        self._fila('TODOS', resultados, total)

        self.decir()
        self.decir('=' * ANCHO)
        self.decir("  TIEMPO POR PRUEBA, DE LA MÁS LENTA A LA MÁS RÁPIDA")
        self.decir('=' * ANCHO)
        self.decir(f"  {'% del total':>11}{'total':>11}{'compilar':>11}{'ejecutar':>12}{'memoria':>11}   prueba")
        for r in sorted(resultados, key=lambda r: -r.total_s):
            self.decir(f"  {porcentaje(r.total_s, total):>11}{tiempo(r.total_s):>11}{tiempo(r.compilacion_s):>11}"
                       f"{tiempo(r.ejecucion_s):>12}{memoria(r.memoria_kb):>11}   {r.caso.dominio}/{r.caso.nombre}")

        self.decir()
        self.decir('=' * ANCHO)
        if not resultados:
            self.decir("  ROJO — no se ejecutó ninguna prueba", color=True)
        elif verdes == len(resultados):
            self.decir(f"  VERDE — {verdes} de {len(resultados)} pruebas · {tiempo(total)}", color=True)
        else:
            self.decir(f"  ROJO — {len(resultados) - verdes} de {len(resultados)} pruebas fallan · {tiempo(total)}", color=True)
            for r in resultados:
                if not r.verde:
                    self.decir(f"    - {r.caso.dominio}/{r.caso.nombre}: {r.caso.descripcion}")
        sin_pruebas = [c for c, _ in dominios if not any(r.caso.dominio == c for r in resultados)]
        if sin_pruebas:
            self.decir(f"  Dominios sin pruebas todavía: {', '.join(sin_pruebas)}")
        self.decir('=' * ANCHO)
        return bool(resultados) and verdes == len(resultados)

    def _fila(self, nombre, rs, total):
        comp, ejec = sum(r.compilacion_s for r in rs), sum(r.ejecucion_s for r in rs)
        verdes = sum(r.verde for r in rs)
        self.decir(f"  {nombre:<16}{len(rs):>8}{verdes:>8}{len(rs) - verdes:>7}{tiempo(comp):>13}{tiempo(ejec):>13}"
                   f"{tiempo(comp + ejec):>12}{porcentaje(comp + ejec, total):>13}")

    def guardar(self, ruta):
        with open(ruta, 'w', encoding='utf-8') as f:
            f.write('\n'.join(self.lineas) + '\n')
