"""Pasa las grabaciones a texto con varios reconocedores, para compararlos con la misma voz.

    python piloto_ia/transcribir.py --motores whisper parakeet
    python piloto_ia/transcribir.py --motores cohere-nano gigaam       (los de candidatos.py)
    python piloto_ia/transcribir.py --motores google --permito-google

Google recibe el audio: solo se usa con --permito-google y si la persona lo autorizó. Los demás son locales.
Lo ya transcrito no se repite.
"""
import argparse
import glob
import os
import sys
import time
import wave

import candidatos
from comun import IDIOMAS, RAIZ, cargar_json, carpeta_privada, guardar_json, utf8_en_consola

MOTORES = ('google', 'local', 'whisper', 'parakeet', 'vosk', *candidatos.CANDIDATOS)     # google y local: los que usa XULIA2


def leer_wav(ruta):
    with wave.open(ruta, 'rb') as w:
        if (w.getframerate(), w.getsampwidth(), w.getnchannels()) != (16000, 2, 1):
            raise ValueError(f"{ruta}: se esperaba WAV mono de 16 kHz y 16 bits")
        return w.readframes(w.getnframes())


def motor_google(idioma):
    import speech_recognition as sr
    r = sr.Recognizer()
    r.operation_timeout = 10
    codigo = {'pt': 'pt-BR', 'es': 'es-ES'}[idioma]

    def transcribir(ruta):
        try:
            return r.recognize_google(sr.AudioData(leer_wav(ruta), 16000, 2), language=codigo)
        except sr.UnknownValueError:
            return ''
    return transcribir


def _dll_de_nvidia():
    """En Windows, las DLL de cuBLAS y cuDNN que instala pip no están en el PATH y Whisper no las encuentra."""
    if os.name != 'nt':
        return
    for base in sys.path:
        for carpeta in glob.glob(os.path.join(base, 'nvidia', '*', 'bin')):
            if carpeta not in os.environ['PATH']:
                os.environ['PATH'] = carpeta + os.pathsep + os.environ['PATH']


def motor_whisper(idioma, dispositivo='auto'):
    _dll_de_nvidia()
    import numpy as np
    from faster_whisper import WhisperModel
    if dispositivo == 'auto':
        import ctranslate2
        dispositivo = 'cuda' if ctranslate2.get_cuda_device_count() else 'cpu'
    modelo = WhisperModel('large-v3-turbo', device=dispositivo, compute_type='int8_float16' if dispositivo == 'cuda' else 'int8')

    def transcribir(ruta):
        # el audio va ya leído: el lector de archivos de faster-whisper 1.2.1 falla con PyAV reciente
        audio = np.frombuffer(leer_wav(ruta), np.int16).astype(np.float32) / 32768
        segmentos, _ = modelo.transcribe(audio, language=idioma, beam_size=1, condition_on_previous_text=False,
                                         without_timestamps=True)
        return ' '.join(s.text.strip() for s in segmentos)
    return transcribir


def motor_parakeet(idioma):
    """Detecta solo el idioma (no se le puede imponer). Va en el procesador: deja la placa para el modelo."""
    import onnx_asr
    modelo = onnx_asr.load_model('nemo-parakeet-tdt-0.6b-v3', quantization='int8', providers=['CPUExecutionProvider'])
    return lambda ruta: modelo.recognize(ruta)


def motor_local(idioma):
    """El mismo modelo y el mismo código con los que XULIA2 reconoce en el equipo (motor_comandos = local)."""
    sys.path.append(RAIZ)
    from local_commands import OpenModel
    modelo = OpenModel({'pt': 'pt-BR', 'es': 'es-ES'}[idioma])
    modelo.start()
    return lambda ruta: modelo.text(leer_wav(ruta))


def motor_vosk(idioma):
    import json
    from vosk import KaldiRecognizer, Model, SetLogLevel
    from grabar import MODELO_VOSK
    SetLogLevel(-1)
    modelo = Model(os.path.join(RAIZ, 'models', MODELO_VOSK[idioma]))

    def transcribir(ruta):
        r = KaldiRecognizer(modelo, 16000)
        r.AcceptWaveform(leer_wav(ruta))
        return json.loads(r.FinalResult()).get('text', '')
    return transcribir


def sesiones(persona=None, idioma=None):
    """[(índice, carpeta)] de las personas grabadas."""
    salida = []
    for ruta in sorted(glob.glob(os.path.join(carpeta_privada('grabaciones'), '*', 'indice.json'))):
        indice = cargar_json(ruta, {})
        if (not persona or indice['persona'] == persona) and (not idioma or indice['idioma'] == idioma):
            salida.append((indice, os.path.dirname(ruta)))
    return salida


def transcribir_sesion(indice, carpeta, motor, funcion):
    """Completa transcripciones.json. Un fallo no se guarda como texto vacío: se reintenta la próxima vez."""
    ruta = os.path.join(carpeta, 'transcripciones.json')
    todas = cargar_json(ruta, {})
    hechas = todas.setdefault(motor, {})
    grabadas = {i: f for i, f in indice['frases'].items() if f.get('archivo')}
    # una frase repetida después de transcribirla tiene otra fecha: se transcribe de nuevo
    pendientes = [(i, f) for i, f in grabadas.items() if hechas.get(i, {}).get('fecha') != f['fecha']]
    for i in set(hechas) - set(grabadas):
        del hechas[i]
    fallos = 0
    if pendientes:
        try:
            funcion(os.path.join(carpeta, pendientes[0][1]['archivo']))   # la primera carga el modelo: no se mide
        except Exception:
            pass
    for i, frase in pendientes:
        inicio = time.perf_counter()
        try:
            texto = funcion(os.path.join(carpeta, frase['archivo']))
        except Exception as exc:
            fallos += 1
            print(f"  {i}: {type(exc).__name__}: {exc}")
            continue
        hechas[i] = {'texto': texto, 'segundos': round(time.perf_counter() - inicio, 3), 'fecha': frase['fecha']}
    guardar_json(ruta, todas)
    return len(pendientes) - fallos, fallos


def main():
    utf8_en_consola()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--motores', nargs='+', choices=MOTORES, default=['whisper', 'parakeet'])
    p.add_argument('--persona')
    p.add_argument('--idioma', choices=IDIOMAS)
    p.add_argument('--permito-google', action='store_true', help='la persona autorizó enviar su voz a Google')
    a = p.parse_args()
    if 'google' in a.motores and not a.permito_google:
        raise SystemExit("Google recibe las grabaciones. Si la persona lo autorizó, añade --permito-google.")
    lista = sesiones(a.persona, a.idioma)
    if not lista:
        raise SystemExit("No hay grabaciones. Empieza por grabar.py.")
    fabricas = {'google': motor_google, 'local': motor_local, 'whisper': motor_whisper, 'parakeet': motor_parakeet, 'vosk': motor_vosk}
    sin_cargar = []
    for motor in a.motores:
        for idioma in IDIOMAS:
            del_idioma = [s for s in lista if s[0]['idioma'] == idioma]
            if not del_idioma:
                continue
            try:
                funcion = fabricas[motor](idioma) if motor in fabricas else candidatos.crear(motor, idioma, leer_wav)
            except Exception as exc:    # uno que falte o no se pueda bajar no deja sin medir a los demás
                sin_cargar.append(f"{motor} ({idioma})")
                print(f"{motor} ({idioma}): no se pudo cargar: {type(exc).__name__}: {exc}")
                continue
            for indice, carpeta in del_idioma:
                hechas, fallos = transcribir_sesion(indice, carpeta, motor, funcion)
                print(f"{motor} {indice['persona']}-{idioma}: {hechas} nuevas, {fallos} fallos")
    if sin_cargar:
        print("AVISO, sin medir:", ', '.join(sin_cargar))


if __name__ == '__main__':
    main()
