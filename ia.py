"""Habla natural: lo que no es un comando se pregunta a un modelo de IA local, que elige uno de los que ya existen.

Tres modos (ia.json, en la carpeta privada del piloto; por defecto «no»):
  no        XULIA2 funciona exactamente igual que sin este archivo.
  sugerir   las reglas de siempre mandan; si ninguna casa, el modelo dice en el panel qué haría, y solo se
            hace si la persona contesta «sí».
  ejecutar  un comando dicho entero se ejecuta al momento; el resto lo decide el modelo, y lo difícil de deshacer
            pide un «sí». Exige haber aprobado la prueba de voz del piloto (aprobado.json) en ese idioma, con ese
            modelo y con el reconocedor que usa XULIA2; si no, se queda en «sugerir».

Además de los comandos hay tareas con textos libres (tareas.json y tareas.py); esas siempre piden un «sí».

Con `"diario": true` en ia.json se guarda, solo en este equipo, lo que se dijo, lo que se sugirió y qué pasó (diario/AAAA-MM-DD.jsonl,
una semana). Nunca lo dictado ni lo deletreado; apagado salvo que la persona lo pida.

El modelo nunca ejecuta: devuelve una clave de comandos.json y XULIA2 la trata como si se hubiera dicho su frase.
Mientras el modelo no responde, XULIA2 trabaja como si el modo fuera «no».
"""
import collections
import http.client
import json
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
from redactar import Redactor  # noqa: E402
from servidor import PUERTO, Servidor  # noqa: E402
import tareas  # noqa: E402

MODOS = ('no', 'sugerir', 'ejecutar')
DEFECTO = {'modo': 'no', 'servidor': f'http://127.0.0.1:{PUERTO}', 'llave': None, 'modelo': 'gemma-4-12b'}
ESPERA = 4            # s: después se avisa y se sigue sin el modelo
REINTENTO = 30        # s entre intentos de volver a hablar con el modelo
CADUCA = 6            # s: una decisión más vieja ya no corresponde a lo que la persona ve
ESPERA_CONFIRMAR = 12
ESPERA_MENSAJE = 90      # un mensaje hay que leerlo entero antes de contestar
DIAS_DIARIO = 7
FRASE_LARGA = 10      # palabras: lo que no es una orden y pasa de aquí es conversación, y al diario va sin el texto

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
        'sugerencia': "Sugestão: {accion}",
        'entendi': "Entendi: {accion}", 'confirmar': "Diga «sim» para fazer ou «não» para cancelar",
        'cancelado': "Cancelado: nada foi feito", 'cambio': "A janela mudou: nada foi feito",
        'sin_respuesta': "A IA não respondeu: sigo com os comandos de sempre", 'lista': "IA pronta",
        'busqueda_abierta': "Pesquisa aberta", 'borrador_abierto': "Mensagem escrita, sem enviar: confira antes",
        'falta_correo': "E-mail escrito, sem enviar: falta o destinatário", 'falta_contacto': "Escolha o contato: nada foi enviado",
        'elige': "Há mais de uma pessoa com o nome {para}: abra a conversa certa (diga «botões» e o número) e eu escrevo a mensagem",
        'no_encontrado': "Não achei {para}: abra a conversa e eu escrevo a mensagem",
        'elige_correo': "Há mais de uma pessoa com esse nome: escolha na lista (diga «botões» e o número). O resto está escrito",
        'no_cargo': "A página não abriu a tempo: não escrevi nada",
        'interrumpido': "Parei: a mensagem não foi escrita",
        'no_comprobado': "Não consegui conferir se é a conversa certa: não escrevi nada",
        'conversacion_abierta': "Conversa aberta",
        'ya_habia': "Já havia um texto por enviar nessa conversa: não mexi",
        'revisa': "Confira a tela: não consegui verificar o que ficou escrito",
        'buscando': "Procurando {para}...",
        'canal_redactar_whatsapp': "WhatsApp para {para}",
        'canal_redactar_correo': "E-mail para {para}",
        'empezar': "Diga «sim» e conte com calma o que quer dizer, ou já comece a falar",
        'ofrecer': "«sim» para deixar escrito, sem enviar. Ou diga o que mudar: «mais carinhosa», «acrescenta que...». «Quero ditar» para falar com calma",
        'oigo': "Fale com calma, sem pressa: pode parar e continuar",
        'oigo_como': "«pronto» quando acabar. «Risca isso» tira a última parte. «Cancelar» sai",
        'escribiendo': "Escrevendo a mensagem...",
        'revisar': "«sim» para deixar escrito, sem enviar. Ou diga o que mudar: «mais curta», «mais comprida», «acrescenta que...», «voltar», «do jeito que eu falei». «Quero ditar» para falar mais",
        'sin_redactor_cambio': "A IA não respondeu: a mensagem ficou como estava",
        'sin_redactor': "A IA não respondeu: ficou o que você falou",
        'sin_cambio': "Não entendi o que mudar na mensagem",
        'que_cambio': "O que você quer mudar?",
        'guardado': "Mensagem guardada por enquanto. Para voltar a ela, diga «recuperar mensagem»",
        'no_abrio': "Não consegui abrir o navegador",
        'tarea_borrar_texto': "apagar «{texto}»", 'tarea_seleccionar_texto': "selecionar «{texto}»",
        'tarea_cambiar_texto': "trocar «{texto}» por «{por}»", 'donde': "{accion} em: {trozo}",
        'no_esta': "Não achei «{texto}» neste texto", 'no_se_lee': "Aqui não consigo ler o texto: não mudei nada",
        'no_cambio': "Não consegui marcar a palavra: não mudei nada", 'cambiado': "Pronto. Para voltar atrás, diga «desfazer»",
        'tarea_buscar_internet': "pesquisar na internet: {texto}", 'tarea_redactar_correo': "escrever e-mail para {para}: «{texto}»",
        'tarea_redactar_whatsapp': "escrever no WhatsApp para {para}: «{texto}»", 'alguien': "(escolher)",
        'modo_no': "Fala natural desligada", 'modo_sugerir': "Sugestões ligadas: a IA mostra o que faria e só faz se você disser «sim»",
        'modo_ejecutar': "Fala natural ligada", 'sin_aprobar': "Falta o teste de voz: por enquanto a IA só faz se você disser «sim»",
    },
    'es': {
        'sugerencia': "Sugerencia: {accion}",
        'entendi': "Entendí: {accion}", 'confirmar': "Di «sí» para hacerlo o «no» para cancelar",
        'cancelado': "Cancelado: no se hizo nada", 'cambio': "La ventana cambió: no se hizo nada",
        'sin_respuesta': "La IA no respondió: sigo con los comandos de siempre", 'lista': "IA lista",
        'busqueda_abierta': "Búsqueda abierta", 'borrador_abierto': "Mensaje escrito, sin enviar: revísalo antes",
        'falta_correo': "Correo escrito, sin enviar: falta el destinatario", 'falta_contacto': "Elige el contacto: no se envió nada",
        'elige': "Hay más de una persona con el nombre {para}: abre la conversación correcta (di «botones» y el número) y escribo el mensaje",
        'no_encontrado': "No encontré {para}: abre la conversación y escribo el mensaje",
        'elige_correo': "Hay más de una persona con ese nombre: elige en la lista (di «botones» y el número). El resto está escrito",
        'no_cargo': "La página no abrió a tiempo: no escribí nada",
        'interrumpido': "Paré: el mensaje no se escribió",
        'no_comprobado': "No pude comprobar si es la conversación correcta: no escribí nada",
        'conversacion_abierta': "Conversación abierta",
        'ya_habia': "Ya había un texto sin enviar en esa conversación: no lo toqué",
        'revisa': "Revisa la pantalla: no pude comprobar lo que quedó escrito",
        'buscando': "Buscando a {para}...",
        'canal_redactar_whatsapp': "WhatsApp para {para}",
        'canal_redactar_correo': "Correo para {para}",
        'empezar': "Di «sí» y cuenta con calma lo que quieres decir, o empieza ya a hablar",
        'ofrecer': "«sí» para dejarlo escrito, sin enviar. O di qué cambiar: «más cariñoso», «añade que...». «Quiero dictar» para hablar con calma",
        'oigo': "Habla con calma, sin prisa: puedes parar y seguir",
        'oigo_como': "«listo» al acabar. «Tacha eso» quita la última parte. «Cancelar» sale",
        'escribiendo': "Escribiendo el mensaje...",
        'revisar': "«sí» para dejarlo escrito, sin enviar. O di qué cambiar: «más corto», «más largo», «añade que...», «volver», «como lo dije». «Quiero dictar» para hablar más",
        'sin_redactor_cambio': "La IA no contestó: el mensaje quedó como estaba",
        'sin_redactor': "La IA no contestó: quedó lo que dijiste",
        'sin_cambio': "No entendí qué cambiar en el mensaje",
        'que_cambio': "¿Qué quieres cambiar?",
        'guardado': "Mensaje guardado por ahora. Para volver a él, di «recuperar mensaje»",
        'no_abrio': "No pude abrir el navegador",
        'tarea_borrar_texto': "borrar «{texto}»", 'tarea_seleccionar_texto': "seleccionar «{texto}»",
        'tarea_cambiar_texto': "cambiar «{texto}» por «{por}»", 'donde': "{accion} en: {trozo}",
        'no_esta': "No encontré «{texto}» en este texto", 'no_se_lee': "Aquí no puedo leer el texto: no cambié nada",
        'no_cambio': "No pude marcar la palabra: no cambié nada", 'cambiado': "Listo. Para volver atrás, di «deshacer»",
        'tarea_buscar_internet': "buscar en internet: {texto}", 'tarea_redactar_correo': "escribir un correo para {para}: «{texto}»",
        'tarea_redactar_whatsapp': "escribir en WhatsApp para {para}: «{texto}»", 'alguien': "(elegir)",
        'modo_no': "Habla natural apagada", 'modo_sugerir': "Sugerencias encendidas: la IA muestra lo que haría y solo lo hace si dices «sí»",
        'modo_ejecutar': "Habla natural encendida", 'sin_aprobar': "Falta la prueba de voz: por ahora la IA solo lo hace si dices «sí»",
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


def dijo_si(texto):
    """¿Está la palabra «sí»? Una sugerencia puede salir de una conversación, y ahí «claro» u «ok» se dicen a otra persona."""
    return bool({'sim', 'si'} & set(sin_acentos(texto).split()))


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
        self.tareas = {t['clave'] for t in leer_json('tareas.json')}
        self.lista = False          # el modelo respondió y está caliente
        self._cola = queue.Queue()
        self._servidor = None
        self._hilo = None
        self._fin = threading.Event()
        self._cerrojo, self._turno = threading.Lock(), threading.Lock()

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
        if comando in self.tareas:
            # el nombre completo del contacto: antes del «sí» hay que ver a cuál de las Marías se escribe
            nombre = tareas.contacto(valor.get('para', ''), tareas.leer_contactos())[0] if valor.get('para') else None
            return self.texto('tarea_' + comando, para=nombre or valor.get('para') or self.texto('alguien'), texto=valor['texto'],
                              por=valor.get('por', ''))
        texto = re.sub(r'\s*\((?:valor|valor:).*\)$', '', self.comandos[comando][codigo(self._idioma())])
        return f'{texto}: {valor}' if valor else texto

    def frase(self, comando, valor=''):
        """La frase con la que las reglas ejecutan ese comando."""
        return self.comandos[comando]['decir_' + codigo(self._idioma())].replace('{valor}', valor).strip()

    def de_riesgo(self, comando, valor=''):
        ficha = self.comandos[comando]
        return bool(ficha.get('riesgo') or (comando == 'button' and _BOTON_DE_RIESGO.search(sin_acentos(valor))))

    # --- diario ---
    def anotar(self, frase, **datos):
        if self.config.get('diario') is not True:
            return
        try:
            carpeta = carpeta_privada('diario')
            for nombre in os.listdir(carpeta):
                ruta = os.path.join(carpeta, nombre)
                if nombre.endswith('.jsonl') and time.time() - os.path.getmtime(ruta) > DIAS_DIARIO * 86400:
                    os.remove(ruta)
            with open(os.path.join(carpeta, time.strftime('%Y-%m-%d.jsonl')), 'a', encoding='utf-8') as f:
                f.write(json.dumps({'hora': time.strftime('%H:%M:%S'), 'frase': frase, **datos}, ensure_ascii=False) + '\n')
        except (Exception, SystemExit) as exc:
            print("IA: no se pudo escribir el diario:", exc)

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

    def redactar(self, clave, para, dicho, actual='', ahora=''):
        """El mensaje ya escrito (ver redactar.py). Tarda segundos: se llama desde otro hilo."""
        redactor = Redactor(self.config['servidor'], codigo(self._idioma()), llave=self.config['llave'])
        with self._turno:
            return redactor.redactar('WhatsApp' if clave == 'redactar_whatsapp' else 'E-mail', para, dicho, actual, ahora)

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
            with self._turno:       # el modelo atiende una pregunta cada vez: esperar turno no es que no conteste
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
