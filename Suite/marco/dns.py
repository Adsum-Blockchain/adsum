"""
    File              : dns.py
    Location          : marco/
    Function          : Red propia de la suite y nameserver de prueba
    Description       : Para probar resolver_dns contra respuestas exactas,
                        sin salir de la máquina y sin privilegios.

                        RED PROPIA. entrar_en_red_propia() mete el proceso
                        de la suite, antes de lanzar nada, en espacios de
                        nombres propios de usuario, montajes y red (lo mismo
                        que unshare -Urmn): levanta la interfaz de lazo
                        (lo) y monta sobre /etc/resolv.conf un archivo de la
                        suite. Todo lo que la suite lanza después, el
                        compilador y cada programa, hereda esa red y ese
                        resolv.conf. Fuera del proceso nada cambia, y al
                        terminar la suite los espacios de nombres
                        desaparecen con ella.

                        NAMESERVER DE PRUEBA. Si la ficha trae "dns", antes
                        de ejecutar el programa se escribe su "resolv" en el
                        resolv.conf de la suite y Servidor escucha por UDP en
                        127.0.0.1:53. Cada consulta que llega se toma de la
                        lista "consultas" de la ficha, en orden: si trae
                        "consulta" (hexadecimal), la que llegó tiene que ser
                        exactamente esa; se responde con los datagramas de
                        "respuestas" (hexadecimal), en orden. Una consulta
                        de más, de menos o distinta es ROJO.

                        Sólo se usa la biblioteca estándar; unshare y mount
                        se llaman por ctypes.
    Dependencias      :
    Dependencias ext. : NINGUNA (Linux con espacios de nombres de usuario)
    Version           : 2.3.0
    Creation Date     : 2026-11-15
    Author            : Andrés Riascos
    Modified by       :

    Propiedad intelectual protegida.
"""

import atexit
import ctypes
import fcntl
import os
import shutil
import socket
import struct
import tempfile
import threading

_CLONE_NEWNS, _CLONE_NEWUSER, _CLONE_NEWNET = 0x00020000, 0x10000000, 0x40000000
_MS_BIND, _MS_REC, _MS_PRIVATE = 0x1000, 0x4000, 0x40000
_SIOCGIFFLAGS, _SIOCSIFFLAGS, _IFF_UP = 0x8913, 0x8914, 0x1
_RESOLV_CONF = '/etc/resolv.conf'
_PUERTO = 53
_IP = '127.0.0.1'

_libc = ctypes.CDLL(None, use_errno=True)
_libc.unshare.argtypes = [ctypes.c_int]
_libc.mount.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_void_p]

_resolv = None          # el resolv.conf de la suite, montado sobre /etc/resolv.conf


def _escribir(ruta, texto):
    with open(ruta, 'w') as f:
        f.write(texto)


def _montar(origen, destino, opciones):
    if _libc.mount(origen and origen.encode(), destino.encode(), None, opciones, None) != 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))


def _levantar_lazo():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        pedido = struct.pack('16sH14s', b'lo', 0, b'')
        banderas = struct.unpack_from('H', fcntl.ioctl(s, _SIOCGIFFLAGS, pedido), 16)[0]
        fcntl.ioctl(s, _SIOCSIFFLAGS, struct.pack('16sH14s', b'lo', banderas | _IFF_UP, b''))


def entrar_en_red_propia():
    """Espacios de nombres propios, lazo arriba y resolv.conf de la suite."""
    global _resolv
    uid, gid = os.getuid(), os.getgid()
    if _libc.unshare(_CLONE_NEWUSER | _CLONE_NEWNS | _CLONE_NEWNET) != 0:
        raise SystemExit("La suite necesita espacios de nombres de usuario para tener su propia red "
                         f"y su propio resolv.conf, y este sistema no los permite: "
                         f"{os.strerror(ctypes.get_errno())}")
    _escribir('/proc/self/setgroups', 'deny')
    _escribir('/proc/self/uid_map', f'0 {uid} 1')
    _escribir('/proc/self/gid_map', f'0 {gid} 1')
    try:
        _montar(None, '/', _MS_REC | _MS_PRIVATE)
        carpeta = tempfile.mkdtemp(prefix='adsum-dns-')
        atexit.register(shutil.rmtree, carpeta, True)
        _resolv = os.path.join(carpeta, 'resolv.conf')
        _escribir(_resolv, f'nameserver {_IP}\n')
        _montar(_resolv, _RESOLV_CONF, _MS_BIND)
        _levantar_lazo()
    except OSError as e:
        raise SystemExit(f"No se pudo preparar la red propia de la suite ({_RESOLV_CONF}, lo): {e}")


def error_en_ficha(dns):
    """Qué está mal en la clave "dns" de una ficha, o '' si está bien."""
    if not isinstance(dns, dict) or set(dns) != {'resolv', 'consultas'}:
        return '"dns" tiene que ser {"resolv": texto, "consultas": [...]}'
    if not isinstance(dns['resolv'], str) or not isinstance(dns['consultas'], list):
        return '"resolv" es el texto de resolv.conf y "consultas" una lista'
    for i, c in enumerate(dns['consultas'], 1):
        if (not isinstance(c, dict) or not set(c) <= {'consulta', 'respuestas'}
                or not isinstance(c.get('respuestas'), list)):
            return f'consulta {i}: se espera {{"consulta": hexadecimal, "respuestas": [hexadecimal]}}'
        for h in ([c['consulta']] if 'consulta' in c else []) + c['respuestas']:
            try:
                bytes.fromhex(h)
            except (TypeError, ValueError):
                return f'consulta {i}: {h!r} no es hexadecimal'
    return ''


class Servidor:
    """El nameserver de una prueba: lo que dice la clave "dns" de su ficha."""

    def __init__(self, dns):
        self.consultas = dns['consultas']
        self.problemas = []
        self.recibidas = 0
        _escribir(_resolv, dns['resolv'])
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind((_IP, _PUERTO))
        self.s.settimeout(0.1)
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()

    def _bucle(self):
        while not self._parar.is_set():
            try:
                llego, origen = self.s.recvfrom(65536)
            except socket.timeout:
                continue
            self.recibidas += 1
            if self.recibidas > len(self.consultas):
                self.problemas.append(f"el nameserver recibió la consulta {self.recibidas} y la ficha "
                                      f"trae {len(self.consultas)}: {llego.hex()}")
                continue
            esperada = self.consultas[self.recibidas - 1]
            if 'consulta' in esperada and llego != bytes.fromhex(esperada['consulta']):
                self.problemas.append(f"consulta {self.recibidas}: llegó {llego.hex()}, "
                                      f"se esperaba {esperada['consulta']}")
            for respuesta in esperada['respuestas']:
                self.s.sendto(bytes.fromhex(respuesta), origen)

    def detener(self):
        """Lo que no cuadró con la ficha: lista vacía si el nameserver recibió lo esperado."""
        self._parar.set()
        self._hilo.join()
        self.s.close()
        _escribir(_resolv, f'nameserver {_IP}\n')
        if self.recibidas < len(self.consultas):
            self.problemas.append(f"el nameserver recibió {self.recibidas} consultas y la ficha "
                                  f"trae {len(self.consultas)}")
        return self.problemas
