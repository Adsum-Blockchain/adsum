"""
    File              : traza.py
    Location          : marco/
    Function          : Ejecuta un programa compilado y lo observa desde fuera
    Description       : El programa corre como proceso aparte, bajo ptrace,
                        con dos paradas: al arrancar y al terminar. Entre las
                        dos se mide el tiempo, así que la cuenta es del
                        programa y no de lo que tarda Python en lanzarlo. En
                        la parada final se lee su memoria pico (VmHWM de
                        /proc/<pid>/status), que es la del programa: el
                        ru_maxrss que entrega wait4 arrastra la memoria del
                        proceso que lo lanzó y no sirve para esto.

                        AZAR CONTROLADO. Una medición cuántica pide azar al
                        procesador con la instrucción RDRAND, así que su
                        resultado cambia en cada corrida. Para compararlo
                        con un valor exacto, preparar_azar() cambia en el
                        ejecutable cada RDRAND por una parada (INT3), y en
                        cada parada correr() le entrega al programa el
                        siguiente valor de la lista que trae la prueba. El
                        programa es el mismo, instrucción por instrucción;
                        sólo cambia de dónde sale el azar.

                        SECRETOS. En la misma parada final se puede leer
                        toda la memoria del programa (/proc/<pid>/mem) y
                        buscar en ella bytes que no deben quedar: una clave
                        privada, su expansión, el nonce de una firma. Lo
                        que el programa borró ya no está; lo que olvidó
                        borrar, sí.

                        ptrace se llama por ctypes: no hace falta ningún
                        paquete ni herramienta instalada.
    Dependencias      :
    Dependencias ext. : NINGUNA
    Version           : 2.3.0
    Creation Date     : 2026-11-10
    Author            : Andrés Riascos
    Modified by       : 

    Propiedad intelectual protegida.    
"""

import ctypes
import os
import signal
import threading
import time

_PTRACE_TRACEME, _PTRACE_CONT, _PTRACE_SETOPTIONS = 0, 7, 0x4200
_PTRACE_GETREGS, _PTRACE_SETREGS = 12, 13
_PTRACE_O_TRACEEXIT, _PTRACE_O_EXITKILL = 0x40, 0x100000
_PARADA_FINAL = signal.SIGTRAP | (6 << 8)          # PTRACE_EVENT_EXIT
_SIN_PTRACE = 126

# RDRAND RAX seguido de su salto de reintento (JNC -6), tal como lo emite
# el compilador, y lo que lo reemplaza: INT3 y cinco NOP, los mismos 6 bytes.
_RDRAND_Y_REINTENTO = b'\x48\x0F\xC7\xF0\x73\xFA'
_PARADA_DE_AZAR = b'\xCC\x90\x90\x90\x90\x90'
_REGISTROS = ctypes.c_ulonglong * 27                   # struct user_regs_struct
_RAX = 10                                              # posición de RAX en ella

_libc = ctypes.CDLL(None, use_errno=True)
_libc.ptrace.restype = ctypes.c_long
_libc.ptrace.argtypes = [ctypes.c_long, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]


def _memoria_pico_kb(pid):
    try:
        with open(f'/proc/{pid}/status') as f:
            for linea in f:
                if linea.startswith('VmHWM:'):
                    return int(linea.split()[1])
    except OSError:
        pass
    return 0


def _secretos_en_memoria(pid, secretos):
    """De `secretos` ({nombre: bytes}), los nombres que siguen en la memoria de `pid`."""
    hallados = set()
    try:
        with open(f'/proc/{pid}/maps') as m, open(f'/proc/{pid}/mem', 'rb', 0) as mem:
            for linea in m:
                rango, permisos = linea.split()[:2]
                if not permisos.startswith('r'):
                    continue
                inicio, fin = (int(x, 16) for x in rango.split('-'))
                try:
                    mem.seek(inicio)
                    zona = mem.read(fin - inicio)
                except (OSError, ValueError, OverflowError):
                    continue
                hallados |= {n for n, b in secretos.items() if b in zona}
    except OSError:
        pass
    return sorted(hallados)


def preparar_azar(ejecutable):
    """
    Cambia en `ejecutable` cada RDRAND por una parada. Devuelve cuántos
    cambió: 0 quiere decir que el programa no pide azar.
    """
    with open(ejecutable, 'rb') as f:
        codigo = f.read()
    sitios = codigo.count(_RDRAND_Y_REINTENTO)
    if sitios:
        with open(ejecutable, 'wb') as f:
            f.write(codigo.replace(_RDRAND_Y_REINTENTO, _PARADA_DE_AZAR))
    return sitios


def correr(ejecutable, entrada, carpeta, limite_s, azar=None, secretos=None):
    """
    Ejecuta `ejecutable` con `carpeta` como directorio de trabajo y
    `entrada` por la entrada estándar.

    `azar` es la lista de valores de 64 bits que recibe el programa, en
    orden, cada vez que pide azar (el ejecutable tiene que haber pasado
    por preparar_azar). Si pide más de los que hay, se le detiene.

    `secretos` ({nombre: bytes}) se buscan en toda la memoria del programa
    al terminar.
    
    Devuelve (código de salida —negativo si murió por una señal—, stdout,
    stderr, segundos, memoria pico en KB, colgado, valores de azar que
    pidió, nombres de los secretos que quedaron en memoria).
    """
    rutas = [os.path.join(carpeta, n) for n in ('.entrada', '.salida', '.error')]
    with open(rutas[0], 'wb') as f:
        f.write(entrada)
    descriptores = [os.open(rutas[0], os.O_RDONLY)] + \
                   [os.open(r, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600) for r in rutas[1:]]

    pid = os.fork()
    if pid == 0:                                            # hijo
        try:
            for destino, d in enumerate(descriptores):
                os.dup2(d, destino)
            os.chdir(carpeta)
            if _libc.ptrace(_PTRACE_TRACEME, 0, None, None) != 0:
                os._exit(_SIN_PTRACE)
            os.execv(ejecutable, [ejecutable])
        finally:
            os._exit(127)
    for d in descriptores:
        os.close(d)

    _, estado = os.waitpid(pid, 0)                          # parado en el exec
    if not os.WIFSTOPPED(estado):
        raise SystemExit("La suite necesita ptrace para medir cada programa y este sistema no lo "
                         "permite (¿kernel.yama.ptrace_scope = 3, o un contenedor sin ese permiso?)")
    _libc.ptrace(_PTRACE_SETOPTIONS, pid, None, ctypes.c_void_p(_PTRACE_O_TRACEEXIT | _PTRACE_O_EXITKILL))

    colgado = threading.Event()
    terminado = threading.Event()

    def matar():
        if not terminado.is_set():
            colgado.set()
            os.kill(pid, signal.SIGKILL)

    guarda = threading.Timer(limite_s, matar)
    guarda.start()
    memoria, entregar, pedidos, hallados = 0, 0, 0, []
    inicio = time.perf_counter()
    while True:
        _libc.ptrace(_PTRACE_CONT, pid, None, ctypes.c_void_p(entregar))
        _, estado = os.waitpid(pid, 0)
        if not os.WIFSTOPPED(estado):
            break
        if estado >> 8 == _PARADA_FINAL:
            segundos = time.perf_counter() - inicio
            memoria, entregar = _memoria_pico_kb(pid), 0
            if secretos:
                hallados = _secretos_en_memoria(pid, secretos)            
        elif azar is not None and estado >> 8 == signal.SIGTRAP:
            pedidos += 1                                    # una parada de azar
            if pedidos > len(azar):
                os.kill(pid, signal.SIGKILL)
            else:
                registros = _REGISTROS()
                _libc.ptrace(_PTRACE_GETREGS, pid, None, ctypes.byref(registros))
                registros[_RAX] = azar[pedidos - 1] & (2 ** 64 - 1)
                _libc.ptrace(_PTRACE_SETREGS, pid, None, ctypes.byref(registros))
            entregar = 0            
        else:
            entregar = os.WSTOPSIG(estado)                  # una señal del programa: se le entrega
    terminado.set()
    guarda.cancel()
    if not memoria:                                         # murió sin parada final (SIGKILL)
        segundos = time.perf_counter() - inicio

    with open(rutas[1], 'rb') as s, open(rutas[2], 'rb') as r:
        salida, error = s.read(), r.read()
    for ruta in rutas:
        os.remove(ruta)
    return (os.waitstatus_to_exitcode(estado), salida, error, segundos, memoria,
            colgado.is_set(), pedidos, hallados)
