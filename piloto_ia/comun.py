"""Piezas comunes del piloto de IA: datos, carpetas privadas, atajos exactos y evaluación.

Las grabaciones y los resultados NUNCA van dentro del repositorio (es público y la voz es un dato personal):
se guardan en %LOCALAPPDATA%\\Xulia2\\piloto o en la carpeta de la variable XULIA2_PILOTO.
"""
import json
import os
import re
import sys
import unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
IDIOMAS = ('pt', 'es')
NINGUNO = 'ninguno'
ARCHIVO_PATRONES = {'pt': 'patterns.pt-BR.txt', 'es': 'patterns.txt'}
# claves del archivo de patrones que no son una orden dicha por el usuario o que no tienen acción
SIN_ORDEN = {'open_app', 'office_tab', 'spell_prefix', 'command_prefix', 'language', 'vosk_language', 'literal_word',
             'recognition_engine', 'recognition_engine_command', 'recognition_engine_dictation'}
_NUMEROS = {'um': '1', 'uma': '1', 'uno': '1', 'una': '1', 'primeira': '1', 'primera': '1',
            'dois': '2', 'duas': '2', 'dos': '2', 'segunda': '2', 'tres': '3', 'terceira': '3', 'tercera': '3',
            'quatro': '4', 'cuatro': '4', 'quarta': '4', 'cuarta': '4', 'cinco': '5', 'quinta': '5'}


def leer_json(nombre):
    with open(os.path.join(AQUI, nombre), encoding='utf-8') as f:
        return json.load(f)


def utf8_en_consola():
    """La consola de Windows no siempre es UTF-8: sin esto, un acento puede detener el programa."""
    for salida in (sys.stdout, sys.stderr):
        try:
            salida.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def carpeta_privada(*partes):
    """Carpeta de datos fuera del repositorio; se niega a usar una que esté dentro."""
    base = os.environ.get('XULIA2_PILOTO') or os.path.join(
        os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'Xulia2', 'piloto')
    base = os.path.realpath(base)
    raiz = os.path.realpath(RAIZ)
    if base == raiz or base.startswith(raiz + os.sep):
        raise SystemExit("XULIA2_PILOTO no puede estar dentro del repositorio: es público.")
    ruta = os.path.join(base, *partes)
    os.makedirs(ruta, exist_ok=True)
    return ruta


def nombre_valido(persona):
    """Un apodo o código, no el nombre completo: va en nombres de carpeta y en el informe."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,20}', persona or ''):
        raise SystemExit("Persona: usa un código corto, con letras sin acento, números, - o _ (por ejemplo, p01).")
    return persona


def guardar_json(ruta, datos):
    """Escribe entero o nada: un corte de luz no deja un archivo a medias."""
    temporal = ruta + '.tmp'
    with open(temporal, 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(temporal, ruta)


def cargar_json(ruta, defecto):
    if not os.path.exists(ruta):
        return defecto
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)


def sin_acentos(texto):
    texto = unicodedata.normalize('NFD', (texto or '').lower())
    texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
    return ' '.join(re.sub(r'[^\w\s]', ' ', texto).split())


# --- atajos ------------------------------------------------------------------------------------

def cargar_atajos(idioma):
    """[(clave, regex)] en el orden del archivo de patrones de ese idioma."""
    atajos = []
    with open(os.path.join(RAIZ, ARCHIVO_PATRONES[idioma]), encoding='utf-8') as f:
        for linea in f:
            linea = linea.rstrip('\n')
            if not linea.strip() or linea.startswith('#') or ' => ' in linea or '=' not in linea:
                continue
            clave, patron = linea.split('=', 1)
            if clave.strip() in SIN_ORDEN or patron.startswith('>'):
                continue
            try:
                atajos.append((clave.strip(), re.compile(patron.strip(), re.IGNORECASE)))
            except re.error:
                continue
    return atajos


def atajo_exacto(texto, atajos):
    """La orden cuya regla ocupa la frase ENTERA, o None. «calculadora» lo es; «mi calculadora se rompió», no."""
    limpio = re.sub(r'[.,;:!?¡¿]+', ' ', texto or '').strip()
    for clave, patron in atajos:
        if patron.fullmatch(limpio):
            return clave
    return None


# --- evaluación -------------------------------------------------------------------------------

def _valor(texto):
    limpio = sin_acentos(texto)
    return _NUMEROS.get(limpio, limpio)


def evaluar(situacion, comando, valor=None):
    """'bien', 'nada' (era una orden y no hizo nada) o 'mal' (haría algo que no se pidió)."""
    if comando in situacion['espera']:
        esperados = situacion.get('valor')
        if esperados and _valor(valor) not in [_valor(v) for v in esperados]:
            return 'mal'
        return 'bien'
    return 'nada' if comando == NINGUNO else 'mal'


def percentil(valores, p):
    """Percentil por rango más cercano; None si no hay datos."""
    if not valores:
        return None
    orden = sorted(valores)
    return orden[max(0, -(-len(orden) * p // 100) - 1)]
