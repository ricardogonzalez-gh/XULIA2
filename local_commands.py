"""Reconocer las órdenes en el propio equipo, sin esperar a Internet.

Se elige con `[general] motor_comandos` de %APPDATA%\\Xulia2\\config.ini, o por voz ("reconhecimento local",
"reconhecimento Microsoft", "reconhecimento Google"):

  google   como siempre: nada de este archivo se usa
  sapi     lista cerrada: Microsoft Speech Platform 11, si está instalado (ver closed_list.cs)
  local    texto libre con un modelo de sherpa-onnx, si está en %LOCALAPPDATA%\\Xulia2\\modelos\\<idioma>. La lista
           cerrada, si también está, ayuda con las palabras sueltas

El dictado se elige aparte, con `motor_dictado` ("ditado local", "ditado Google"): `google`, o `local`, el mismo modelo de
texto libre (ver local_dictation.py). La lista cerrada no sirve para dictar.

Lo que aquí no queda claro sigue el camino de siempre, así que quitar un motor nunca deja a nadie sin órdenes.

Una lista cerrada siempre contesta algo de la lista: una conversación también la toma por una orden. Por eso lleva
también frases corrientes (ORDINARY), que si ganan no son nada, y solo decide sola si está muy segura y la orden no es
cara de equivocar. Si duda, tiene que sonar como lo que escribió otro reconocedor.
"""
import configparser
import glob
import os
import re
import struct
import subprocess
import threading
import time

COMMANDS, DICTATION = "motor_comandos", "motor_dictado"
ENGINES = {COMMANDS: ("google", "sapi", "local"), DICTATION: ("google", "local")}
_VARIABLES = {COMMANDS: "XULIA2_MOTOR", DICTATION: "XULIA2_DICTADO"}
RATE = 16000
SURE = 0.7          # confianza con la que la lista cerrada decide sola
SURE_NUMBER = 0.8   # un número: "sessenta" y "setenta" suenan casi igual y es otro botón
DOUBT = 0.3         # con menos no se la tiene en cuenta
ALIKE = 0.3         # si duda, distancia máxima con lo que escribió el otro reconocedor (ver vocabulary.py)
SHORT = 4           # palabras: una frase más larga que no es una orden es conversación, y no se pregunta a nadie más

_FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Xulia2")
_CONFIG = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Xulia2", "config.ini")
_FRAMEWORK = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Microsoft.NET", "Framework", "v4.0.30319", "csc.exe")
_SPEECH = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "assembly", "GAC_MSIL", "Microsoft.Speech", "11.*", "Microsoft.Speech.dll")

ORDINARY = {
    "pt": """eu acho que sim|não sei|tá bom|está bem|muito obrigado|obrigada|bom dia|boa tarde|boa noite|tudo bem|como vai|até logo|
        até amanhã|por favor|com licença|desculpa|espera um pouco|espera aí|já vou|vem cá|vem aqui|olha isso|você viu|você sabe|
        o que foi|o que é isso|quem é|onde está|quando vai ser|por que não|como assim|que horas são|hoje não|amanhã cedo|depois eu vejo|
        agora não|daqui a pouco|mais tarde|na semana que vem|no mês passado|ontem à noite|ele disse|ela falou|eles vieram|a gente vai|
        nós fomos|eu quero|eu preciso|eu tenho|eu estava|vou sair|vou dormir|vou comer|vamos embora|vamos lá|pode ser|pode deixar|deixa comigo|
        fica aí|senta aqui|abre a porta|fecha a porta|fecha a janela|abre a janela|acende a luz|apaga a luz|liga a televisão|desliga isso|
        traz água|me dá isso|pega o telefone|põe na mesa|está na cozinha|está no quarto|está na sala|a comida está pronta|o almoço|o jantar|
        o café|o remédio|o médico|a enfermeira|a minha mãe|o meu pai|o meu irmão|a minha filha|o vizinho|o cachorro|a criança|as crianças|
        o carro|o ônibus|a rua|a casa|o trabalho|a escola|o dinheiro|o banco|a conta|a reunião|a consulta|o hospital|a cadeira|a cama|
        o jogo|o filme|a música|a novela|o jornal|a notícia|o presidente|o governo|a cidade|o Brasil|muito bom|muito ruim|que legal|que pena|
        nossa|puxa|é verdade|é mesmo|com certeza|de jeito nenhum|nem pensar|sim senhor|não senhor|alô|oi|tchau|um beijo|um abraço|
        faz tempo|faz calor|está frio|está chovendo|que dia é hoje|segunda-feira|sexta-feira|janeiro|dezembro|dez reais|mil reais|
        uma hora|duas horas|meia hora|cinco minutos|dois anos|três dias|quatro pessoas|muita gente|todo mundo|ninguém|alguém|alguma coisa|
        nada disso|tudo isso|outra vez|de novo não|mais ou menos|pelo menos|por enquanto|de repente|na verdade|por exemplo|quer dizer|
        então tá|e aí|sei lá|isso mesmo|deixa pra lá|não entendi|não ouvi|fala mais alto|repete|cadê|achei|perdi|quebrou|funciona|
        acabou|começou|terminou|chegou|caiu|subiu|desceu|entrou|saiu|voltou|ficou|parou de chover|está doendo|estou cansado|estou com fome|
        estou com sede|a página do livro|o final do filme|o início do ano|a tela da televisão|o botão da camisa|a seta do carro""",
    "es": """creo que sí|no sé|está bien|muchas gracias|buenos días|buenas tardes|buenas noches|qué tal|cómo estás|hasta luego|
        hasta mañana|por favor|perdona|espera un poco|ya voy|ven aquí|mira esto|has visto|qué pasa|qué es eso|quién es|dónde está|
        cuándo será|por qué no|cómo dices|qué hora es|hoy no|mañana temprano|luego lo veo|ahora no|dentro de un rato|más tarde|
        la semana que viene|el mes pasado|anoche|él dijo|ella dijo|vinieron ellos|vamos a ir|fuimos nosotros|yo quiero|necesito|yo tengo|
        yo estaba|voy a salir|voy a dormir|voy a comer|vámonos|vamos allá|puede ser|déjalo|quédate ahí|siéntate aquí|abre la puerta|
        cierra la puerta|cierra la ventana|abre la ventana|enciende la luz|apaga la luz|pon la televisión|apaga eso|trae agua|dame eso|
        coge el teléfono|ponlo en la mesa|está en la cocina|está en el cuarto|la comida está lista|el almuerzo|la cena|el café|
        la medicina|el médico|la enfermera|mi madre|mi padre|mi hermano|mi hija|el vecino|el perro|los niños|el coche|el autobús|la calle|
        la casa|el trabajo|la escuela|el dinero|el banco|la cuenta|la reunión|la consulta|el hospital|la silla|la cama|el partido|la película|
        la música|el periódico|la noticia|el presidente|el gobierno|la ciudad|muy bueno|muy malo|qué bien|qué pena|vaya|es verdad|claro|
        por supuesto|de ninguna manera|ni hablar|sí señor|no señor|diga|hola|adiós|un beso|un abrazo|hace tiempo|hace calor|hace frío|
        está lloviendo|qué día es hoy|el lunes|el viernes|enero|diciembre|diez euros|mil euros|una hora|dos horas|media hora|cinco minutos|
        dos años|tres días|cuatro personas|mucha gente|todo el mundo|nadie|alguien|alguna cosa|nada de eso|todo eso|otra vez no|más o menos|
        por lo menos|por ahora|de repente|en realidad|por ejemplo|quiero decir|yo qué sé|eso mismo|no entendí|no te oigo|habla más alto|
        repite|lo encontré|lo perdí|se rompió|funciona|se acabó|empezó|terminó|llegó|se cayó|subió|bajó|entró|salió|volvió|se quedó|
        ha parado de llover|me duele|estoy cansado|tengo hambre|tengo sed|la página del libro|el final de la película|el inicio del año""",
}


def ordinary(language):
    return [" ".join(phrase.split()) for phrase in ORDINARY.get(language[:2], "").split("|") if phrase.strip()]


_UNITS = {
    "pt": "um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove",
    "es": "uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho "
          "diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis veintisiete veintiocho veintinueve",
}
_TENS = {"pt": (" e ", "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa"),
         "es": (" y ", "veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa")}
_HUNDREDS = {"pt": ("cem", "cento e ", "duzentos", "duzentos e ", "trezentos"), "es": ("cien", "ciento ", "doscientos", "doscientos ", "trescientos")}


def numbers(language):
    """Del 1 al 300 en palabras: los botones y las casillas de la rejilla. Sin ellos en pantalla, no son órdenes."""
    language = language[:2]
    if language not in _UNITS:
        return []
    said = _UNITS[language].split()
    joint, tens = _TENS[language]
    for ten, word in enumerate(tens.split(), 2):
        if ten * 10 > len(said):
            said.append(word)
            said += [word + joint + unit for unit in said[:9]]
    one, over_one, two, over_two, three = _HUNDREDS[language]
    small = said[:99]
    return small + [one] + [over_one + number for number in small] + [two] + [over_two + number for number in small] + [three]


def chosen_engine(use=COMMANDS):
    """La variable de entorno manda; si no, config.ini; por defecto, google."""
    choice = os.environ.get(_VARIABLES[use])
    if not choice:
        try:
            config = configparser.ConfigParser()
            config.read(_CONFIG, encoding="utf-8")
            choice = config.get("general", use, fallback="")
        except Exception:
            choice = ""
    choice = (choice or "").strip().lower()
    return choice if choice in ENGINES[use] else "google"


def choose_engine(engine, use=COMMANDS):
    """Lo guarda para la próxima vez. Cambia solo su línea de config.ini: configparser borraría los comentarios."""
    line, text = f"{use} = {engine}", ""
    if os.path.exists(_CONFIG):
        with open(_CONFIG, encoding="utf-8-sig") as file:
            text = file.read()
    text, changed = re.subn(rf"(?mi)^\s*{use}\s*[=:].*$", line, text, count=1)
    if not changed:
        text, changed = re.subn(r"(?mi)^\[general\][ \t]*$", "[general]\n" + line, text, count=1)
    if not changed:
        text = text.rstrip() + ("\n\n" if text.strip() else "") + "[general]\n" + line + "\n"
    os.makedirs(os.path.dirname(_CONFIG), exist_ok=True)
    with open(_CONFIG, "w", encoding="utf-8") as file:
        file.write(text)


def to_16k(audio):
    """El audio de speech_recognition como 16 kHz, 16 bits, mono."""
    return audio.get_raw_data(convert_rate=RATE, convert_width=2)


class ClosedList:
    """Lista cerrada de frases, en un proceso de 32 bits que vive mientras vive Xulia2."""

    ANSWER_IN = 1.5     # s: si tarda más, se le deja por muerto y se arranca otro
    RESTARTS = 3        # si sigue muriendo, se deja de intentar: queda el otro reconocedor

    def __init__(self, phrases, language):
        self._phrases, self._language = list(phrases), language
        self._ordinary = set(ordinary(language)) - set(self._phrases)
        self._lock = threading.Lock()
        self._process, self._restarts, self._stopped = None, 0, False

    @staticmethod
    def program():
        """El .exe, compilado la primera vez con el compilador que trae Windows. None si no se puede."""
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "closed_list.cs")
        library = glob.glob(_SPEECH)
        target = os.path.join(_FOLDER, "closed_list.exe")
        if not library or not os.path.exists(source):
            return None
        if not os.path.exists(target) or os.path.getmtime(target) < os.path.getmtime(source):
            os.makedirs(_FOLDER, exist_ok=True)
            result = subprocess.run([_FRAMEWORK, "/nologo", "/platform:x86", "/target:exe", "/r:" + library[-1], "/out:" + target, source],
                                    capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                return None
        return target

    def start(self):
        program = self.program()
        if program is None:
            raise RuntimeError("Microsoft Speech Platform 11 no está instalado")
        listing = os.path.join(_FOLDER, f"ordenes.{self._language}.txt")
        with open(listing, "w", encoding="utf-8") as file:
            file.write("\n".join(self._phrases + sorted(self._ordinary)))
        # si Xulia2 muere sin avisar, se le cierra la entrada y termina solo
        process = subprocess.Popen([program, self._language, listing], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        if process.stdout.readline().strip() != b"listo" or self._stopped:
            self._end(process)
            raise RuntimeError("la lista cerrada no arrancó: ¿falta el idioma?")
        self._process = process

    def stop(self):
        self._stopped = True
        process, self._process = self._process, None
        if process is not None:
            self._end(process)

    @staticmethod
    def _end(process):
        process.kill()
        process.wait()
        for pipe in (process.stdin, process.stdout):
            try:
                pipe.close()
            except OSError:
                pass    # tenía algo a medio mandar

    def _restart(self):
        """En otro hilo: la frase que lo encontró muerto no espera, la entiende el otro reconocedor."""
        self._restarts += 1
        try:
            self.start()
            print("Reconocimiento local: la lista cerrada volvió a arrancar")
        except Exception as exc:
            print("Reconocimiento local:", exc)

    def best(self, data):
        """(frase | None, confianza). None también si ganó una frase corriente."""
        with self._lock:
            process = self._process
            if process is None or process.poll() is not None:
                if process is not None and self._restarts < self.RESTARTS and not self._stopped:
                    self._process = None
                    threading.Thread(target=self._restart, daemon=True).start()
                return None, 0.0
            watchdog = threading.Timer(self.ANSWER_IN, process.kill)    # sin él, leer su respuesta podría no acabar nunca
            watchdog.start()
            try:
                process.stdin.write(struct.pack("<i", len(data)) + data)
                process.stdin.flush()
                confidence, _, phrase = process.stdout.readline().decode("utf-8").rstrip("\r\n").partition("\t")
            except OSError:
                return None, 0.0    # acaba de morir: a la próxima se arranca otro
            finally:
                watchdog.cancel()
        return (phrase if phrase and phrase not in self._ordinary else None), float(confidence or 0)


class OpenModel:
    """Texto libre con un modelo de sherpa-onnx (transductor de NeMo): FastConformer, Parakeet..."""

    def __init__(self, language, folder=None):
        self._folder = folder or os.path.join(_FOLDER, "modelos", language)
        self._recognizer = None

    def start(self):
        import sherpa_onnx
        part = lambda name: (glob.glob(os.path.join(self._folder, name + "*.onnx")) or [""])[0]
        if not part("encoder"):
            raise RuntimeError(f"no hay un modelo en {self._folder}")
        self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=part("encoder"), decoder=part("decoder"), joiner=part("joiner"), tokens=os.path.join(self._folder, "tokens.txt"),
            num_threads=2, model_type="nemo_transducer")

    def hear(self, samples):
        """El resultado de sherpa-onnx, con los instantes de cada trozo de palabra. Se puede pedir desde varios hilos."""
        import numpy
        stream = self._recognizer.create_stream()
        stream.accept_waveform(RATE, samples.astype(numpy.float32) / 32768)
        self._recognizer.decode_stream(stream)
        return stream.result

    def text(self, data):
        import numpy
        return self.hear(numpy.frombuffer(data, numpy.int16)).text.strip()


class Guess:
    """Lo que entendieron los motores del equipo. `order`: `text` es una orden y no hay que preguntar a nadie más."""

    def __init__(self, text="", order=False, phrase=None, confidence=0.0, times=None):
        self.text, self.order, self.phrase, self.confidence, self.times = text, order, phrase, confidence, times or {}


class LocalCommands:
    """Junta lo anterior. `is_order(texto)`: si lo es ahora mismo, según el modo en que esté el asistente."""

    def __init__(self, vocabulary, language, is_order, engine, opened=None, closed=None):
        """`opened`: un OpenModel ya arrancado, que puede servir también para dictar; por eso no se para aquí."""
        self.vocabulary, self.engine, self._is_order, self._opened = vocabulary, engine, is_order, opened
        self._closed = closed or ClosedList(vocabulary.distinct + numbers(language), language)

    def start(self):
        try:
            self._closed.start()
        except Exception as exc:
            print("Reconocimiento local: sin lista cerrada:", exc)
            self._closed = None

    def stop(self):
        if self._closed is not None:
            self._closed.stop()

    @property
    def ready(self):
        return self._closed is not None or self._opened is not None

    def recognize(self, audio):
        """Un Guess. Si no trae una orden, hay que preguntar a otro reconocedor y pasar por `better` lo que diga."""
        data, guess = to_16k(audio), Guess()
        if self._opened is not None:
            guess.text = self._ask("opened", self._opened.text, data, guess) or ""
            if guess.text and self._is_order(guess.text):
                guess.order = True
                return guess
        if self._closed is not None:
            guess.phrase, guess.confidence = self._ask("closed", self._closed.best, data, guess) or (None, 0.0)
            if self._opened is None:
                if guess.confidence >= (SURE if guess.phrase in self.vocabulary.key else SURE_NUMBER) and self._trusted(guess.phrase):
                    guess.text, guess.order = guess.phrase, True
                return guess
        better = self.better(guess.text, guess)
        if better:
            guess.text, guess.order = better, True
        return guess

    def is_conversation(self, guess):
        """Se entendió entera y no es una orden: preguntar a otro no la convertirá en una."""
        return not guess.order and len(guess.text.split()) > SHORT

    def better(self, text, guess):
        """La orden que se quiso decir, aunque otro reconocedor escribiera `text`; None si no se sabe."""
        if not text:
            return None
        if (guess.confidence >= DOUBT and self._trusted(guess.phrase) and abs(len(text.split()) - len(guess.phrase.split())) <= 1
                and self.vocabulary.alike(text, guess.phrase) <= ALIKE):
            return guess.phrase
        closest = self.vocabulary.closest(text)
        return closest if closest and self._is_order(closest) else None

    def _trusted(self, phrase):
        """¿Basta con que la lista cerrada la haya oído? No si es cara de equivocar: esa hay que oírla tal cual."""
        return bool(phrase) and not self.vocabulary.costly(phrase) and self._is_order(phrase)

    @staticmethod
    def _ask(name, function, data, guess):
        started = time.time()
        try:
            return function(data)
        except Exception as exc:
            print("Reconocimiento local:", type(exc).__name__, exc)
            return None
        finally:
            guess.times[name] = time.time() - started
