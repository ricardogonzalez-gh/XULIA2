"""Revisa si la estación está lista para el piloto. No instala ni cambia nada.

    python piloto_ia/revisar.py
"""
import importlib.util
import os
import shutil
import subprocess
import sys

from comun import RAIZ, carpeta_privada, leer_json, utf8_en_consola
from servidor import ruta_llama


SIN_VENTANA = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def placa():
    """(bien, texto) según nvidia-smi."""
    exe = shutil.which('nvidia-smi')
    if not exe:
        return False, "no aparece nvidia-smi: instala el controlador de NVIDIA"
    try:
        r = subprocess.run([exe, '--query-gpu=name,driver_version,memory.total,memory.used', '--format=csv,noheader,nounits'],
                           capture_output=True, text=True, timeout=20, creationflags=SIN_VENTANA)
        nombre, controlador, total, usada = [x.strip() for x in r.stdout.strip().splitlines()[0].split(',')]
        libre = (int(total) - int(usada)) / 1024
    except (OSError, subprocess.TimeoutExpired, IndexError, ValueError) as exc:
        return False, f"nvidia-smi no respondió bien ({exc})"
    return True, f"{nombre}, controlador {controlador}, {libre:.1f} GB libres de {int(total) / 1024:.1f} GB"


def llama():
    exe = ruta_llama()
    if not exe:
        return False, "falta llama-server : abre preparar_estacao.bat"
    try:
        r = subprocess.run([exe, '--list-devices'], capture_output=True, text=True, timeout=60, encoding='utf-8', errors='replace',
                           creationflags=SIN_VENTANA)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{exe} no arranca ({exc})"
    texto = r.stdout + r.stderr
    if r.returncode:
        return False, f"{exe} no arranca (código {r.returncode})"
    if 'CUDA' not in texto and 'Vulkan' not in texto:
        return False, f"{exe} no ve la placa: ¿es la versión CUDA, con los archivos cudart al lado?"
    return True, exe


def microfono():
    try:
        import pyaudio
        audio = pyaudio.PyAudio()
        try:
            return True, audio.get_default_input_device_info()['name']
        finally:
            audio.terminate()
    except ImportError:
        return False, "falta: pip install PyAudio"
    except OSError:
        return False, "Windows no tiene un micrófono predeterminado"


def disco():
    libre = shutil.disk_usage(carpeta_privada()).free / 1e9
    hace_falta = sum(m['gb'] for m in leer_json('modelos.json').values()) + 5
    return libre >= hace_falta, f"{libre:.0f} GB libres; los cuatro modelos y la voz piden unos {hace_falta:.0f} GB"


def modulo(nombre, paquete, arreglo=None):
    hay = importlib.util.find_spec(nombre) is not None
    return hay, 'instalado' if hay else arreglo or f'falta: pip install {paquete}'


def main():
    utf8_en_consola()
    pruebas = [
        ('Python', (sys.version_info >= (3, 11) and sys.maxsize > 2**32, sys.version.split()[0])),
        ('Placa de vídeo', placa()), ('llama-server', llama()), ('Micrófono', microfono()), ('Disco', disco()),
        ('Ventana (tkinter)', modulo('tkinter', '', 'falta: reinstala Python con «tcl/tk» marcado')), ('Mandos de voz (Vosk)', modulo('vosk', 'vosk')),
        ('Whisper', modulo('faster_whisper', 'faster-whisper')), ('Parakeet', modulo('onnx_asr', 'onnx-asr[cpu,hub]')),
        ('Modelos de Vosk', (all(os.path.isdir(os.path.join(RAIZ, 'models', m)) for m in
                                 ('vosk-model-small-pt-0.3', 'vosk-model-small-es-0.42')), 'carpeta models de XULIA2')),
    ]
    for nombre, (bien, detalle) in pruebas:
        print(f"{'BIEN ' if bien else 'FALTA'}  {nombre}: {detalle}")
    return 0 if all(bien for _, (bien, _) in pruebas) else 1


if __name__ == '__main__':
    sys.exit(main())
