"""Arranca y para llama-server con uno de los modelos de modelos.json. Solo atiende a este ordenador."""
import http.client
import os
import shutil
import socket
import subprocess
import time

from comun import carpeta_privada, leer_json

PUERTO = 8091   # no es el 8080 habitual: así no choca con otro llama-server abierto


def ruta_llama():
    """llama-server: variable LLAMA_SERVER, carpeta privada «llama» o PATH."""
    exe = 'llama-server.exe' if os.name == 'nt' else 'llama-server'
    candidatos = [os.environ.get('LLAMA_SERVER'), os.path.join(carpeta_privada('llama'), exe), shutil.which('llama-server')]
    return next((c for c in candidatos if c and os.path.isfile(c)), None)


def argumentos(modelo, turnos=1):
    """Línea de órdenes. `modelo` es una entrada de modelos.json o la ruta de un .gguf."""
    if str(modelo).lower().endswith('.gguf'):
        origen, extra = ['-m', modelo], []
    else:
        ficha = leer_json('modelos.json')[modelo]
        descargado = os.path.join(carpeta_privada('modelos'), ficha['archivo'])   # lo deja preparar.py
        origen = ['-m', descargado] if os.path.isfile(descargado) else ['-hf', ficha['hf']]
        extra = ficha.get('extra', [])
    # sin -ngl: llama.cpp pone en la placa todo lo que quepa y el resto en la RAM
    # -c es el total y se reparte entre los turnos; 6144 cubre la lista de órdenes y la frase
    return origen + ['--no-mmproj', '--host', '127.0.0.1', '--port', str(PUERTO), '-np', str(turnos),
                     '-c', str(6144 * turnos), '--reasoning', 'off'] + extra


class Servidor:
    """with Servidor('gemma-4-12b') as url: ..."""

    def __init__(self, modelo, turnos=1, espera=3600):
        self.modelo, self.turnos, self.espera = modelo, turnos, espera
        self.proceso = self.registro = None
        self.sigue = lambda: True   # quien lo use puede cortar la espera

    def __enter__(self):
        exe = ruta_llama()
        if not exe:
            raise SystemExit("No encuentro llama-server. Abre preparar_estacao.bat.")
        try:
            socket.create_connection(('127.0.0.1', PUERTO), 1).close()
        except OSError:
            pass
        else:   # sin esto se mediría el modelo del otro servidor creyendo que es este
            raise SystemExit("Ya hay una IA encendida en este ordenador. Cierra XULIA2 y vuelve a intentarlo.")
        self.ruta_registro = os.path.join(carpeta_privada('registros'), 'llama-server.txt')
        self.registro = open(self.ruta_registro, 'w', encoding='utf-8', errors='replace')
        self.proceso = subprocess.Popen([exe] + argumentos(self.modelo, self.turnos),
                                        stdout=self.registro, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            self._esperar()
        except BaseException:
            self.__exit__()
            raise
        return f'http://127.0.0.1:{PUERTO}'

    def _esperar(self):
        fin = time.time() + self.espera   # la primera vez incluye la descarga del modelo
        while time.time() < fin:
            if not self.sigue():
                raise SystemExit("Arranque cancelado.")
            if self.proceso.poll() is not None:
                raise SystemExit(f"llama-server se cerró al cargar {self.modelo}. Detalle: {self.ruta_registro}")
            try:
                conexion = http.client.HTTPConnection('127.0.0.1', PUERTO, timeout=3)
                conexion.request('GET', '/health')
                if conexion.getresponse().status == 200:
                    return
            except OSError:
                pass
            time.sleep(1)
        raise SystemExit(f"{self.modelo} no terminó de cargar a tiempo. Detalle: {self.ruta_registro}")

    def __exit__(self, *_):
        if self.proceso and self.proceso.poll() is None:
            self.proceso.terminate()
            try:
                self.proceso.wait(20)
            except subprocess.TimeoutExpired:
                self.proceso.kill()
        if self.registro:
            self.registro.close()
