"""Reconocedores candidatos, para compararlos con las mismas grabaciones. XULIA2 no usa nada de este archivo.

Todos corren en el procesador con sherpa-onnx, la biblioteca del reconocimiento local de XULIA2, así que la placa queda
para el modelo de lenguaje. Cada uno se descarga la primera vez, en una versión fija, a la carpeta privada.
"""
import os

from comun import carpeta_privada, leer_json

HILOS = 2           # los mismos que usa XULIA2 (local_commands.OpenModel)
_TRES = ('encoder', 'decoder', 'joiner')


def _transductor(repositorio, version, archivos, tipo='nemo_transducer', gb=0.7, **extra):
    return {'repositorio': repositorio, 'version': version, 'archivos': archivos, 'tipo': tipo, 'gb': gb, **extra}


def _cohere(repositorio, version, gb):
    return {'repositorio': repositorio, 'version': version, 'tipo': 'cohere', 'gb': gb,
            'archivos': {'encoder': 'encoder.onnx', 'decoder': 'decoder.onnx', 'tokens': 'tokens.txt'},
            'pesos': ['encoder.onnx.data', 'decoder.onnx.data']}


def _nombres(formato, carpeta='', **otros):
    return {**{p: carpeta + formato.format(p) for p in _TRES}, 'tokens': carpeta + 'tokens.txt', **otros}


_ULTRA = ('csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-ultra-int8', '4b0343cafa24552cee726dedd0c36d7aaf97d87d')
_TINY = {'pt': 'e19e528a67604ca116a5a8ec9a250135abfeff26', 'es': '2f8bb9676dd2a8a73799eab81b4c08d8f71f2313'}

# nombre -> ficha, o {idioma: ficha} si hay un modelo por idioma
CANDIDATOS = {
    'cohere-nano': _cohere('Sporer/sherpa-onnx-cohere-transcribe-2.0-nano-int8', '9bff1a1247b6d156ed361deecbebbc644faeba79', 0.5),
    'parakeet-ultra': _transductor(*_ULTRA, _nombres('{}.int8.onnx')),
    # el mismo, avisado de cuáles son las órdenes de XULIA2
    'parakeet-ultra-comandos': _transductor(*_ULTRA, _nombres('{}.int8.onnx', bpe='bpe.vocab'), comandos=True),
    'gigaam': _transductor('iamrlufe/GigaAM-Multilingual-v2-sherpa-onnx', 'ac6589b4e4a3b03043c3a224d84296f0b9967dc9',
                           {**_nombres('{}.onnx', '8bit/'), 'encoder': '8bit/encoder.int8.onnx'}, gb=0.8),
    # la conversión indica GPL-3.0 (el original ya es Apache-2.0): sirve para medir, no para repartirla con XULIA2
    'tinyasr': {i: _transductor(f'csukuangfj/sherpa-onnx-tiny-asr-zipformer-{i}-int8', v, _nombres('{}.int8.onnx'),
                                tipo='transducer', gb=0.1) for i, v in _TINY.items()},
    'cohere-grande': _cohere('sakurasui/cohere-transcribe-2.0-sherpa-onnx-int8', '547f4f99834883cb3ce964a83d538ea476f5ccfb', 2.2),
}


def ficha(nombre, idioma):
    f = CANDIDATOS[nombre]
    return f if 'repositorio' in f else f[idioma]


def descargar(f):
    """{pieza: ruta}. Lo que ya está no se vuelve a bajar, y entonces no hace falta Internet."""
    # la descarga normal es más lenta que Xet, pero pasa por más redes
    os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
    from huggingface_hub import hf_hub_download
    carpeta = carpeta_privada('voz', f['repositorio'].split('/')[1])
    traer = lambda nombre: hf_hub_download(f['repositorio'], nombre, revision=f['version'], local_dir=carpeta)
    for nombre in f.get('pesos', ()):       # el .onnx los busca a su lado
        traer(nombre)
    return {pieza: traer(nombre) for pieza, nombre in f['archivos'].items()}


def lista_de_comandos(idioma):
    """Las órdenes de comandos.json, una por línea; las que llevan un valor, como «aba {valor}», no sirven aquí."""
    dichas = {c['decir_' + idioma].lower() for c in leer_json('comandos.json') if '{' not in c.get('decir_' + idioma, '{')}
    ruta = os.path.join(carpeta_privada('voz'), f'comandos_{idioma}.txt')
    with open(ruta, 'w', encoding='utf-8', newline='\n') as f:
        f.writelines(linea + '\n' for d in sorted(dichas) for linea in (d, d.capitalize()))
    return ruta


def crear(nombre, idioma, leer):
    """Función ruta de WAV -> texto. `leer`: devuelve las muestras de 16 bits a 16 kHz."""
    f = ficha(nombre, idioma)
    import numpy as np
    import sherpa_onnx
    print(f"{nombre}: preparando (la primera vez descarga unos {f['gb']} GB)...", flush=True)
    piezas = descargar(f)
    bpe = piezas.pop('bpe', None)
    if f['tipo'] == 'cohere':
        reconocedor = sherpa_onnx.OfflineRecognizer.from_cohere_transcribe(**piezas, language=idioma, num_threads=HILOS)
    else:
        extra = {}
        if f.get('comandos'):
            extra = {'decoding_method': 'modified_beam_search', 'hotwords_file': lista_de_comandos(idioma), 'hotwords_score': 1.5,
                     'modeling_unit': 'bpe', 'bpe_vocab': bpe}
        reconocedor = sherpa_onnx.OfflineRecognizer.from_transducer(**piezas, model_type=f['tipo'], num_threads=HILOS, **extra)

    def transcribir(ruta):
        s = reconocedor.create_stream()
        s.accept_waveform(16000, np.frombuffer(leer(ruta), np.int16).astype(np.float32) / 32768)
        reconocedor.decode_stream(s)
        return s.result.text.strip()
    return transcribir
