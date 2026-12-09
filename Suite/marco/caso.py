"""
    File              : caso.py
    Location          : marco/
    Function          : Una prueba: un programa Adsum y lo que debe hacer
    Description       : Cada prueba son tres archivos con el mismo nombre
                        dentro de dominios/<dominio>/:

                          nombre.adsum   el programa, tal como lo compilaría
                                         cualquiera a mano
                          nombre.salida  lo que debe escribir por la salida
                                         estándar, byte a byte
                          nombre.ficha   JSON: "descripcion" y, si no son
                                         los valores por omisión, "avisos"
                                         (líneas por la salida de error, 0),
                                         "codigo" (código de salida, 0),
                                         "entrada" (lo que recibe por la
                                         entrada estándar, vacío) y "azar"
                                         (lista de valores de 64 bits que
                                         el programa recibe cada vez que
                                         pide azar al procesador; sin esta
                                         clave usa el azar real)

                        Si la ficha trae "compila": false, la prueba es al
                        revés: el compilador tiene que RECHAZAR el programa.
                        Entonces nombre.salida no es lo que escribe el
                        programa (no llega a existir) sino lo que dice el
                        compilador: de cada error, la línea del mensaje y
                        la línea "  --> archivo:línea" que le sigue.

                        Si la ficha trae "archivos", antes de ejecutar el
                        programa se copian a su carpeta: cada clave es el
                        nombre que tendrá allí (puede llevar subcarpetas) y
                        cada valor, el archivo de origen dentro de la
                        carpeta del dominio. Así una prueba recibe datos
                        que un texto de Adsum no puede escribir, como un
                        paquete binario.

                        Si la ficha trae "secretos" ({nombre: hexadecimal}),
                        al terminar el programa se busca cada uno en toda
                        su memoria: si alguno sigue ahí, es ROJO.

                        Si la ficha trae "espec" (texto), la prueba exige
                        una regla de la especificación y ese texto la
                        nombra. No cambia el veredicto: si la prueba sale
                        ROJO, el reporte dice qué regla no se cumple.

                        Si la ficha trae "dns" ({"resolv": texto,
                        "consultas": [...]}), el programa corre con ese
                        resolv.conf y con el nameserver de prueba de
                        marco/dns.py en 127.0.0.1:53, que espera esas
                        consultas en orden y responde a cada una con sus
                        datagramas. Una consulta de más, de menos o
                        distinta es ROJO.

                        Si la ficha trae "destino" (p. ej. "ibm_heron"), el
                        programa se compila para ese destino y no se
                        ejecuta: lo que el compilador escribe en el archivo
                        de salida se compara byte a byte con nombre.salida.
                        Así se prueban los destinos QPU, cuyo resultado es
                        un programa de texto (OpenQASM 3), no un binario.
                        Con "compila": false, el rechazo es para ese
                        destino.
                                         
                        El veredicto lo da la suite, no el programa: VERDE
                        si compila, termina con el código esperado, escribe
                        exactamente la salida esperada y emite el número de
                        avisos esperado. Si la ficha trae "azar", además
                        tiene que pedir exactamente esos valores: ni uno
                        más ni uno menos. Con "compila": false es VERDE si
                        el compilador lo rechaza con exactamente esos
                        errores. Cualquier otra cosa es ROJO.

                        De cada prueba se mide el tiempo de compilación, el
                        tiempo de ejecución y la memoria pico del programa.
                        El tiempo se informa; no decide el veredicto. El
                        único límite es de guarda: un programa que no
                        termina en LIMITE_EJECUCION_S está colgado.
    Dependencias      : marco.dns, marco.traza
    Dependencias ext. : NINGUNA
    Version           : 2.3.0
    Creation Date     : 2026-11-10
    Author            : Andrés Riascos
    Modified by       : 

    Propiedad intelectual protegida.    
"""

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Optional

from marco import dns, traza

LIMITE_EJECUCION_S = 120


@dataclass
class Caso:
    dominio: str
    nombre: str
    fuente: str
    descripcion: str
    salida: bytes
    avisos: int = 0
    codigo: int = 0
    entrada: bytes = b''
    azar: Optional[List[int]] = None
    compila: bool = True
    archivos: Optional[Dict[str, str]] = None
    secretos: Optional[Dict[str, bytes]] = None
    espec: Optional[str] = None
    dns: Optional[dict] = None
    destino: Optional[str] = None


@dataclass
class Resultado:
    caso: Caso
    verde: bool
    motivo: str = ''
    compilacion_s: float = 0.0
    ejecucion_s: float = 0.0
    memoria_kb: int = 0

    @property
    def total_s(self):
        return self.compilacion_s + self.ejecucion_s


def cargar(carpeta_dominios, solo=None):
    """
    ([(clave, nombre)] de cada dominio, [Caso] por dominio y por nombre).
    Una prueba incompleta detiene la suite.
    """
    dominios, casos = [], []
    for clave in sorted(os.listdir(carpeta_dominios)):
        carpeta = os.path.join(carpeta_dominios, clave)
        if not os.path.isdir(carpeta) or (solo and clave != solo):
            continue
        try:
            with open(os.path.join(carpeta, 'dominio.txt'), encoding='utf-8') as f:
                dominios.append((clave, f.read().strip()))
        except OSError as e:
            raise SystemExit(f"Dominio sin nombre {clave}: {e}")
        for archivo in sorted(os.listdir(carpeta)):
            if not archivo.endswith('.adsum'):
                continue
            base = os.path.join(carpeta, archivo[:-len('.adsum')])
            try:
                with open(base + '.ficha', encoding='utf-8') as f:
                    ficha = json.load(f)
                with open(base + '.salida', 'rb') as f:
                    salida = f.read()
            except (OSError, ValueError) as e:
                raise SystemExit(f"Prueba incompleta {clave}/{archivo}: {e}")
            sobran = set(ficha) - {'descripcion', 'avisos', 'codigo', 'entrada', 'azar', 'compila', 'archivos', 'secretos', 'espec', 'dns', 'destino'}
            if sobran or 'descripcion' not in ficha:
                raise SystemExit(f"Ficha inválida {clave}/{archivo}: claves {sorted(ficha)}")
            if 'espec' in ficha and (not isinstance(ficha['espec'], str) or not ficha['espec'].strip()):
                raise SystemExit(f"Ficha inválida {clave}/{archivo}: \"espec\" tiene que ser el texto de la regla")
            if 'dns' in ficha and dns.error_en_ficha(ficha['dns']):
                raise SystemExit(f"Ficha inválida {clave}/{archivo}: {dns.error_en_ficha(ficha['dns'])}")
            archivos = {}
            for destino, origen in ficha.get('archivos', {}).items():
                if os.path.isabs(destino) or '..' in destino.split('/'):
                    raise SystemExit(f"Ficha inválida {clave}/{archivo}: {destino} sale de la carpeta de la prueba")
                archivos[destino] = os.path.join(carpeta, origen)
                if not os.path.isfile(archivos[destino]):
                    raise SystemExit(f"Prueba incompleta {clave}/{archivo}: falta {origen}")            
            casos.append(Caso(clave, archivo[:-len('.adsum')], base + '.adsum', ficha['descripcion'],
                              salida, ficha.get('avisos', 0), ficha.get('codigo', 0),
                              ficha.get('entrada', '').encode('utf-8'), ficha.get('azar'),
                              ficha.get('compila', True), archivos or None,
                              {n: bytes.fromhex(h) for n, h in ficha.get('secretos', {}).items()} or None,
                              ficha.get('espec'), ficha.get('dns'), ficha.get('destino')))
    if solo and not dominios:
        raise SystemExit(f"No existe el dominio {solo} en {carpeta_dominios}")
    return dominios, casos


def _primera_diferencia(esperada, obtenida):
    e, o = esperada.decode('utf-8', 'replace').split('\n'), obtenida.decode('utf-8', 'replace').split('\n')
    for i in range(max(len(e), len(o))):
        le = e[i] if i < len(e) else '(no hay más líneas)'
        lo = o[i] if i < len(o) else '(no hay más líneas)'
        if le != lo:
            return f"línea {i + 1} de la salida\n  Esperado : {le[:300]!r}\n  Obtenido : {lo[:300]!r}"
    return ''

def _errores(dicho, fuente, destino):
    """
    Lo que dijo el compilador al rechazar, sin su avance: se quitan el
    encabezado (termina en " · <destino>)"), los pasos "[n/6]" y la línea
    del registro (termina en ".log"). La carpeta de la prueba se borra de
    cada ruta, para que el texto no dependa de dónde está la suite.
    """
    carpeta, errores = os.path.dirname(fuente) + os.sep, []
    for linea in dicho.splitlines():
        if (not linea.strip() or linea.startswith('[') or linea.rstrip().endswith(f' · {destino})')
                or linea.rstrip().endswith('.log')):
            continue
        errores.append(linea.replace(carpeta, ''))
    return ''.join(l + '\n' for l in errores).encode('utf-8')


def _rechazo(caso, compilo, t_comp, dicho, destino):
    """Resultado de una prueba que el compilador tiene que rechazar."""
    if compilo:
        return Resultado(caso, False, "el compilador lo aceptó y tenía que rechazarlo", t_comp)
    errores = _errores(dicho, caso.fuente, destino)
    if errores != caso.salida:
        return Resultado(caso, False, "el compilador lo rechazó, pero no con los errores esperados\n"
                         + _primera_diferencia(caso.salida, errores), t_comp)
    return Resultado(caso, True, '', t_comp)

def ejecutar(caso, adsum):
    """Compila y ejecuta la prueba en una carpeta propia y vacía. Devuelve su Resultado."""
    with tempfile.TemporaryDirectory(prefix='adsum-prueba-') as carpeta:
        ejecutable = os.path.join(carpeta, 'programa')
        destino = caso.destino or adsum.destino
        ok, t_comp, dicho = adsum.compilar(caso.fuente, ejecutable, carpeta, destino)
        if not caso.compila:
            return _rechazo(caso, ok, t_comp, dicho, destino)
        if not ok:
            errores = '\n'.join('  ' + l for l in dicho.splitlines() if l.strip() and not l.startswith('['))
            return Resultado(caso, False, "no compila\n" + errores[:1500], t_comp)
        if caso.destino:                    # lo que sale es un archivo de texto
            with open(ejecutable, 'rb') as f:
                producido = f.read()
            if producido != caso.salida:
                return Resultado(caso, False, _primera_diferencia(caso.salida, producido), t_comp)
            return Resultado(caso, True, '', t_comp)
        for sobra in os.listdir(carpeta):
            if sobra != 'programa':
                os.remove(os.path.join(carpeta, sobra))
        for destino, origen in (caso.archivos or {}).items():
            ruta = os.path.join(carpeta, destino)
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            shutil.copyfile(origen, ruta)                
        sitios = traza.preparar_azar(ejecutable) if caso.azar is not None else 0
        servidor = dns.Servidor(caso.dns) if caso.dns is not None else None
        try:
            codigo, salida, error, t_ejec, memoria, colgado, pedidos, hallados = traza.correr(
                ejecutable, caso.entrada, carpeta, LIMITE_EJECUCION_S, caso.azar, caso.secretos)
        finally:
            problemas_dns = servidor.detener() if servidor else []

    motivos = []
    detenido = caso.azar is not None and pedidos > len(caso.azar)     # se le acabó el azar de la ficha
    if caso.azar is not None and pedidos != len(caso.azar):
        motivos.append(f"el programa pidió azar {pedidos} veces y la ficha trae {len(caso.azar)} valores"
                       if sitios else "la ficha trae azar y el programa no lo pide en ninguna parte")
    if hallados:
        motivos.append("quedó en la memoria del programa al terminar: " + ", ".join(hallados))
    motivos.extend(problemas_dns)
    if colgado:
        motivos.append(f"no terminó en {LIMITE_EJECUCION_S} s")
    elif detenido:
        pass        
    elif codigo < 0:
        motivos.append(f"el programa murió por la señal {-codigo}")
    elif codigo != caso.codigo:
        motivos.append(f"código de salida {codigo}, esperado {caso.codigo}")
    if salida != caso.salida:
        motivos.append(_primera_diferencia(caso.salida, salida))
    avisos = [l for l in error.decode('utf-8', 'replace').splitlines() if l.strip()]
    if len(avisos) != caso.avisos:
        motivos.append(f"{len(avisos)} avisos por la salida de error, esperados {caso.avisos}"
                       + ''.join(f"\n  - {a[:160]}" for a in avisos[:6]))
    return Resultado(caso, not motivos, '\n'.join(motivos), t_comp, t_ejec, memoria)
