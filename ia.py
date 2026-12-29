"""Habla natural: lo que no es un comando se pregunta a un modelo de IA local, que elige uno de los que ya existen.

Tres modos (ia.json, en la carpeta privada del piloto; por defecto «no»):
  no        XULIA2 funciona exactamente igual que sin este archivo.
  sugerir   las reglas de siempre mandan; si ninguna casa, el modelo dice en el panel qué haría. NO ejecuta nada.
  ejecutar  un comando dicho entero se ejecuta al momento; el resto lo decide el modelo, y lo difícil de deshacer
            pide un «sí». Exige haber aprobado la prueba de voz del piloto (aprobado.json) en ese idioma, con ese
            modelo y con el reconocedor que usa XULIA2; si no, se queda en «sugerir».

El modelo nunca ejecuta: devuelve una clave de comandos.json y XULIA2 la trata como si se hubiera dicho su frase.
Mientras el modelo no responde, XULIA2 trabaja como si el modo fuera «no».
"""
import collections
import http.client
import os
import queue
import re
import sys
import threading
import time
import urllib.parse

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'piloto_ia'))
from comun import NINGUNO, cargar_json, carpeta_privada, guardar_json, leer_json, sin_acentos  # noqa: E402
from decidir import Decisor  # noqa: E402
from servidor import PUERTO, Servidor  # noqa: E402

MODOS = ('no', 'sugerir', 'ejecutar')
DEFECTO = {'modo': 'no', 'servidor': f'http://127.0.0.1:{PUERTO}', 'llave': None, 'modelo': 'gemma-4-12b'}
ESPERA = 4            # s: después se avisa y se sigue sin el modelo
REINTENTO = 30        # s entre intentos de volver a hablar con el modelo
CADUCA = 6            # s: una decisión más vieja ya no corresponde a lo que la persona ve
ESPERA_CONFIRMAR = 12

# nombres de botón que envían, pagan, borran o cierran
_BOTON_DE_RIESGO = re.compile(
    r"\b(envi\w*|mand\w*|pag\w*|compr\w*|finaliz\w*|confirm\w*|exclu\w*|elimin\w*|apag\w*|borr\w*|remov\w*|delet\w*|"
    r"public\w*|post\w*|transfer\w*|pix|fech\w*|cerr\w*|salir|sair|aceit\w*|acept\w*|desinstal\w*|format\w*|"
    r"send|pay|buy|remove|submit|close)\b")
_SI = {'sim', 'si', 'isso', 'eso', 'pode', 'puedes', 'claro', 'confirmo', 'ok', 'dale'}
_RELLENO = {'por', 'favor', 'fechar', 'fecha', 'cerrar', 'cierra', 'fazer', 'hacer', 'hazlo', 'faz', 'apagar', 'apaga', 'borrar',
            'borra', 'clicar', 'a', 'o', 'la', 'el', 'lo', 'janela', 'ventana', 'linha', 'linea'}
_NO = {'nao', 'no', 'cancelar', 'cancela', 'deixa', 'dejalo', 'nunca'}

TEXTOS = {
    'pt': {
        'sugerencia': "Sugestão: {accion}", 'nada_hecho': "Nada foi feito. Para fazer, diga «{frase}»",
        'entendi': "Entendi: {accion}", 'confirmar': "Diga «sim» para fazer ou «não» para cancelar",
        'cancelado': "Cancelado: nada foi feito", 'cambio': "A janela mudou: nada foi feito",
        'sin_respuesta': "A IA não respondeu: sigo com os comandos de sempre", 'lista': "IA pronta",
        'modo_no': "Fala natural desligada", 'modo_sugerir': "Sugestões ligadas: a IA mostra o que faria, sem fazer",
        'modo_ejecutar': "Fala natural ligada", 'sin_aprobar': "Falta o teste de voz: por enquanto a IA só sugere",
    },
    'es': {
        'sugerencia': "Sugerencia: {accion}", 'nada_hecho': "No se hizo nada. Para hacerlo, di «{frase}»",
        'entendi': "Entendí: {accion}", 'confirmar': "Di «sí» para hacerlo o «no» para cancelar",
        'cancelado': "Cancelado: no se hizo nada", 'cambio': "La ventana cambió: no se hizo nada",
        'sin_respuesta': "La IA no respondió: sigo con los comandos de siempre", 'lista': "IA lista",
        'modo_no': "Habla natural apagada", 'modo_sugerir': "Sugerencias encendidas: la IA muestra lo que haría, sin hacerlo",
        'modo_ejecutar': "Habla natural encendida", 'sin_aprobar': "Falta la prueba de voz: por ahora la IA solo sugiere",
    },
}

# lo que el hilo del modelo deja en la cola de comandos
Decision = collections.namedtuple('Decision', 'texto comando valor error momento epoca ventana')


def codigo(idioma):
    return 'pt' if (idioma or '').lower().startswith('pt') else 'es'


def respuesta(texto):
    """True (sí), False (no) o None (otra cosa). «sim, pode fechar» es sí; «sim, mas espera» es otra cosa."""
    palabras = sin_acentos(texto).split()
    if not palabras or len(palabras) > 6:
        return None
    if set(palabras) <= _NO | _RELLENO and set(palabras) & _NO:
        return False
    if set(palabras) <= _SI | _RELLENO and set(palabras) & _SI:
        return True
    return None


def leer_config():
    try:
        config = {**DEFECTO, **cargar_json(os.path.join(carpeta_privada(), 'ia.json'), {})}
    except (Exception, SystemExit) as exc:
        print("IA: no se pudo leer ia.json:", exc)
        return dict(DEFECTO)
    if config['modo'] not in MODOS:
        config['modo'] = 'no'
    return config


def aprobado(idioma, modelo, voz):
    """¿Pasó alguien la prueba de voz con esta combinación? Lo escribe comparar.py, nunca este programa."""
    try:
        return f'{codigo(idioma)}/{modelo}/{voz}' in cargar_json(os.path.join(carpeta_privada(), 'aprobado.json'), {})
    except (Exception, SystemExit):
        return False


class IA:
    """La conversación con el modelo, en hilos propios: nunca retrasa la escucha ni un comando.

    entregar(Decision)  se llama desde el hilo del modelo
    """

    def __init__(self, idioma, voz, entregar, avisar=lambda clave: None):
        self._idioma, self._voz, self._entregar, self._avisar = idioma, voz, entregar, avisar
        self.config = leer_config()
        self.comandos = {c['clave']: c for c in leer_json('comandos.json')}
        self.lista = False          # el modelo respondió y está caliente
        self._cola = queue.Queue()
        self._servidor = None
        self._hilo = None
        self._fin = threading.Event()
        self._cerrojo = threading.Lock()

    # --- modo ---
    @property
    def modo(self):
        """El modo que vale ahora mismo, no el pedido."""
        modo = self.config['modo']
        if modo == 'no' or not self.lista:
            return 'no'
        if modo == 'ejecutar' and not self.puede_ejecutar():
            return 'sugerir'
        return modo

    def puede_ejecutar(self):
        return aprobado(self._idioma(), self.config['modelo'], self._voz())

    def cambiar_modo(self, modo):
        """Guarda el modo y devuelve la clave del aviso."""
        self.config['modo'] = modo
        try:
            guardar_json(os.path.join(carpeta_privada(), 'ia.json'), self.config)
        except (Exception, SystemExit) as exc:
            print("IA: no se pudo guardar ia.json:", exc)
        if modo == 'no':
            self.cerrar()
        else:
            self.arrancar()
        return 'sin_aprobar' if modo == 'ejecutar' and not self.puede_ejecutar() else 'modo_' + modo

    def texto(self, clave, **datos):
        return TEXTOS[codigo(self._idioma())][clave].format(**datos)

    # --- lo que hay que saber de cada comando ---
    def accion(self, comando, valor=''):
        """«fechar a janela atual»"""
        texto = re.sub(r'\s*\((?:valor|valor:).*\)$', '', self.comandos[comando][codigo(self._idioma())])
        return f'{texto}: {valor}' if valor else texto

    def frase(self, comando, valor=''):
        """La frase con la que las reglas ejecutan ese comando."""
        return self.comandos[comando]['decir_' + codigo(self._idioma())].replace('{valor}', valor).strip()

    def de_riesgo(self, comando, valor=''):
        ficha = self.comandos[comando]
        return bool(ficha.get('riesgo') or (comando == 'button' and _BOTON_DE_RIESGO.search(sin_acentos(valor))))

    # --- hilos ---
    def arrancar(self):
        with self._cerrojo:
            if self.config['modo'] == 'no' or (self._hilo and self._hilo.is_alive() and not self._fin.is_set()):
                return
            self._fin = threading.Event()
            self._cola = queue.Queue()
            self._hilo = threading.Thread(target=self._trabajar, args=(self._fin, self._cola), daemon=True)
            self._hilo.start()

    def cerrar(self):
        with self._cerrojo:
            self._fin.set()
            self.lista = False
            servidor, self._servidor = self._servidor, None
        if servidor:
            servidor.__exit__()

    def preguntar(self, texto, epoca, ventana):
        self._cola.put((texto, epoca, ventana, time.time()))

    def _trabajar(self, fin, cola):
        decisores = {}

        def decidir(texto, espera):
            idioma = codigo(self._idioma())
            if idioma not in decisores:
                decisores[idioma] = Decisor(self.config['servidor'], idioma, llave=self.config['llave'],
                                            comandos=list(self.comandos.values()))
            decisores[idioma].espera = espera
            return decisores[idioma].decidir(texto)

        while not fin.is_set():
            if not self.lista:
                try:
                    listo = self._conectar(fin) and not decidir('.', 120)['error']   # la primera lee toda la lista de órdenes
                except (Exception, SystemExit) as exc:
                    print("IA:", exc)
                    listo = False
                if not listo:
                    fin.wait(REINTENTO)
                    continue
                if fin.is_set():
                    return
                self.lista = True
                self._avisar('lista')
            try:
                texto, epoca, ventana, momento = cola.get(timeout=0.5)
            except queue.Empty:
                continue
            d = decidir(texto, ESPERA)
            if fin.is_set():
                return
            if d['error']:
                print("IA: sin respuesta:", d['error'])
                self.lista = False
            self._entregar(Decision(texto, d['comando'], d['valor'], d['error'], momento, epoca, ventana))

    def _conectar(self, fin):
        """True si hay servidor. El de este mismo ordenador se enciende solo."""
        partes = urllib.parse.urlparse(self.config['servidor'])
        if partes.hostname not in ('127.0.0.1', 'localhost'):
            return True   # lo comprueba la primera pregunta
        try:
            conexion = http.client.HTTPConnection(partes.netloc, timeout=3)
            conexion.request('GET', '/health')
            if conexion.getresponse().status == 200:
                return True
        except OSError:
            pass
        anterior, self._servidor = self._servidor, None
        if anterior:
            anterior.__exit__()
        servidor = Servidor(self.config['modelo'], espera=300)
        servidor.sigue = lambda: not fin.is_set()
        servidor.__enter__()
        with self._cerrojo:
            if not fin.is_set():
                self._servidor = servidor
                return True
        servidor.__exit__()
        return False
