"""La puntuación que se oye: puntos, comas e interrogaciones de quien dicta hablando con naturalidad, sin decirlas.

El modelo del equipo puntúa por la entonación, pero no se le puede creer tal cual: en cada pausa pone un punto, también a
mitad de una frase, y en un texto seguido casi todos los puntos se le vuelven comas. Lo que sí hace bien, y es lo que se
aprovecha aquí:
  - oído el final de una frase junto con el comienzo de la siguiente, distingue si la pausa era a mitad de la oración: ahí
    no pone nada. Por eso el punto no se escribe al callarse, sino al empezar la frase siguiente;
  - oída cada oración por separado, distingue la pregunta de la afirmación;
  - con las pausas más largas de lo que fueron, encuentra más finales. Se alargan en el audio, no hay que esperarlas.

Oír tres veces la frase tardaría el triple; se hace a la vez, y casi todo cabe en el silencio con el que termina.
Todo se hace con el audio en memoria; aquí no se guarda ni se envía nada.
"""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy

RATE = 16000
SHORTEST_PAUSE = 0.12       # s: menos es la oclusión de una consonante
STRETCHED = 1.0             # s: lo que pasa a durar una pausa más corta
LONG_PAUSE = 0.45           # s: de aquí en adelante, una coma del modelo suele ser un punto
TAIL, HEAD = 5.0, 3.0       # s de la frase anterior y de la nueva que se oyen juntas
SHORTEST_SENTENCE = 3       # palabras
VOICE = 0.3
WAIT = 1.2                  # s que se espera por la puntuación desde que se saben las palabras; en un equipo lento, sin ella

# lo que sigue a una coma, no a un punto; y lo que no puede ser la última palabra de una oración
_JOINS = {"pt": "e mas ou porque pois que então porém nem para pra de do da dos das em no na nos nas com sem até ao aos à às cujo cuja",
          "es": "y e pero o u porque pues que entonces ni para de del en con sin hasta al cuyo cuya"}
_NOT_LAST = {"pt": "e mas ou porque que o a os as um uma de do da dos das em no na nos nas com sem para pra por ao aos à às se meu minha seu sua muito",
             "es": "y e pero o u porque que el la los las un una de del en con sin para por al se mi mis su sus muy"}

# con mayúscula en medio de lo dicho, no son un nombre: el modelo oyó que ahí empieza otra oración
_OPENS = {"pt": "a o as os um uma eu ele ela você vocês nós eles elas isso isto esse essa este esta já não se quem quando como onde mas depois "
                "agora ontem hoje amanhã vamos vou acho pode podemos preciso também então por para em no na",
          "es": "el la los las un una yo él ella tú usted ustedes nosotros ellos ellas eso esto ese esa este esta ya no si quién quien cuando "
                "cuándo como cómo donde dónde pero después ahora ayer hoy mañana vamos voy creo puede podemos necesito también entonces por para en"}
# empieza así y es pregunta, aunque se diga sin entonación
_ASKS = {"pt": r"(qual|quais|cadê|por que|será que|quanto custa|quantos|quantas)\b", "es": r"(cuál|cuáles|por qué|cuánto cuesta|cuántos|cuántas)\b"}


class Heard:
    """Una frase dictada. `end`: el signo que se oyó al final ("." o "?", "" si quedó a medias). `joint`: el que toca entre
    la frase anterior (`previous`) y esta; None si no se sabe. `tail`: el audio con el que se comparará la siguiente."""
    def __init__(self, text, end="", joint=None, tail=None, previous=None):
        self.text, self.end, self.joint, self.tail, self.previous = text, end, joint, tail, previous


class _Word:
    def __init__(self, text, start):
        self.text, self.start, self.mark = text, start, ""

    def __str__(self):
        return self.text + self.mark


def _bare(word):
    return re.sub(r"[^\w-]", "", str(word)).lower()


def words_of(result):
    """Las palabras de un resultado de sherpa-onnx, cada una con su instante y el signo que la sigue."""
    words = []
    for token, start in zip(result.tokens, result.timestamps):
        clean = token.strip(" ▁")
        if clean and clean in ".,?!":
            if words:
                words[-1].mark = clean
        elif token[:1] in " ▁" or not words:
            words.append(_Word(clean, start))
        else:
            words[-1].text += clean
    for word in words:      # "quQuem": al empezar una oración, a veces repite el comienzo de la palabra
        again = re.match(r"([^\W\d_]{1,3})(?=[^\W\d_])", word.text)
        for size in range(3, 0, -1):
            if again and word.text[:size].islower() and word.text[size:size + 1].isupper() and word.text[size:].lower().startswith(word.text[:size]):
                word.text = word.text[size:]
                break
    return [word for word in words if word.text]


class _Listening:
    """Lo que se está oyendo de una frase. `plain`: tal como se dijo; está antes que lo demás."""
    def __init__(self, samples, previous, plain):
        self.samples, self.previous, self.plain = samples, previous, plain
        self.longer = self.places = self.stretched = self.joint = None


class NaturalPunctuation:
    def __init__(self, hear, language, detector):
        """`hear(muestras)` -> resultado de sherpa-onnx; `detector`: el de Silero, para encontrar las pausas."""
        self._hear, self._detector = hear, detector
        self._at_once = ThreadPoolExecutor(3, "puntuacion")
        self._one_by_one = threading.Lock()     # el detector tiene memoria
        self._joins = set(_JOINS.get(language[:2], "").split())
        self._not_last = set(_NOT_LAST.get(language[:2], "").split())
        self._opens = set(_OPENS.get(language[:2], "").split())
        self._asks = re.compile(_ASKS.get(language[:2], r"(?!)"), re.I)

    def pauses(self, samples):
        """[(inicio, fin)] en muestras de los silencios que quedan entre dos palabras."""
        size = self._detector.chunk_samples()
        with self._one_by_one:
            self._detector.reset()
            voiced = [self._detector.process_chunk(samples[at:at + size].tobytes()) >= VOICE for at in range(0, len(samples) - size + 1, size)]
        found, quiet, spoken = [], None, False
        for at, voice in zip(range(0, len(samples), size), voiced):
            if voice:
                if quiet is not None and spoken and at - quiet >= SHORTEST_PAUSE * RATE:
                    found.append((quiet, at))
                quiet, spoken = None, True
            elif quiet is None:
                quiet = at
        return found

    @staticmethod
    def _stretch(samples, pauses):
        """(el audio con las pausas alargadas, [(inicio, fin, lo que duraba)] en segundos del audio nuevo)."""
        pieces, places, done, added = [], [], 0, 0
        for start, end in pauses:
            missing = max(0, int(STRETCHED * RATE) - (end - start))
            middle = (start + end) // 2
            # se repite el propio silencio, al derecho y al revés: un cero absoluto en medio del ruido sonaría a corte
            quiet = samples[start + (end - start) // 4:end - (end - start) // 4]
            filler = numpy.resize(numpy.concatenate([quiet[::-1], quiet]), missing) if len(quiet) else numpy.zeros(missing, samples.dtype)
            pieces += [samples[done:middle], filler]
            places.append(((start + added) / RATE, (end + added + missing) / RATE, (end - start) / RATE))
            done, added = middle, added + missing
        return numpy.concatenate(pieces + [samples[done:]]), places

    def _is_sentence_end(self, before, after, mark, pause):
        """`before`, `after`: las palabras de cada lado."""
        if mark in (".", "?", "!") or (after[0].text[:1].isupper() and _bare(after[0]) in self._opens and _bare(before[-1]) not in self._not_last):
            return True
        return (mark == "," and pause >= LONG_PAUSE and len(after) >= SHORTEST_SENTENCE and len(before) >= SHORTEST_SENTENCE
                and _bare(after[0]) not in self._joins)

    def _joint(self, tail, samples):
        """El signo entre la frase anterior y esta: "" si la pausa fue a mitad de la oración."""
        words = words_of(self._hear(numpy.concatenate([tail, samples[:int(HEAD * RATE)]])))
        limit = len(tail) / RATE
        before, after = [word for word in words if word.start < limit], [word for word in words if word.start >= limit]
        if not before or not after:
            return None
        if _bare(before[-1]) in self._not_last:
            return ""
        mark = before[-1].mark
        return "." if self._is_sentence_end(before, after, mark, LONG_PAUSE) else mark

    def begin(self, data, previous=None):
        """Empieza a oír la frase (16 kHz, 16 bits). `previous`: el Heard de la anterior."""
        samples = numpy.frombuffer(data, numpy.int16)
        listening = _Listening(samples, previous, self._at_once.submit(self._hear, samples))
        listening.longer, listening.places = self._stretch(samples, self.pauses(samples))
        if listening.places:
            listening.stretched = self._at_once.submit(self._hear, listening.longer)
        if previous is not None and previous.tail is not None:
            listening.joint = self._at_once.submit(self._joint, previous.tail, samples)
        return listening

    def finish(self, listening):
        """El Heard de lo que se empezó a oír con `begin`; None si tarda demasiado."""
        result = listening.plain.result()
        try:
            return self._punctuate(listening, result, time.monotonic() + WAIT)
        except TimeoutError:
            return None

    def _punctuate(self, listening, result, deadline):
        def answer(hearing):
            return hearing.result(timeout=max(0, deadline - time.monotonic()))
        samples, longer, places, previous = listening.samples, listening.longer, listening.places, listening.previous
        words = words_of(answer(listening.stretched) if listening.stretched else result)
        if not words:
            return None
        # dónde acaba cada oración dentro de la frase
        first, sentences = 0, []
        for index in range(1, len(words)):
            place = next((place for place in places if words[index - 1].start < (place[0] + place[1]) / 2 <= words[index].start + 0.1), None)
            if self._is_sentence_end(words[first:index], words[index:], words[index - 1].mark, place[2] if place else 0):
                at = words[index].start
                sentences.append((first, index, place or (at, at)))
                first = index
        plain = words_of(result)
        asked = plain and plain[-1].mark == "?"
        alone, begin = {}, 0.0
        for first, last, place in sentences + [(first, len(words), None)]:
            end = place[1] if place else len(longer) / RATE
            if self._asks.match(" ".join(map(str, words[first:last]))) or (not place and asked):
                words[last - 1].mark = "?"
            elif sentences:     # cada oración, por separado: es como se distingue la pregunta
                alone[last - 1] = self._at_once.submit(self._hear, longer[int(begin * RATE):int(end * RATE)])
            if place:
                begin = place[0]
                words[last].text = words[last].text[0].upper() + words[last].text[1:]
        for index, hearing in alone.items():
            apart = words_of(answer(hearing))
            words[index].mark = "?" if apart and apart[-1].mark == "?" else "."
        end = words[-1].mark
        if _bare(words[-1]) in self._not_last:
            end = ""
        words[-1].mark = ""
        joint = answer(listening.joint) if listening.joint else None
        if joint and previous.end == "?" and joint == ".":
            joint = "?"
        return Heard(" ".join(map(str, words)), "." if end == "," else end, joint, samples[-int(TAIL * RATE):], previous)
