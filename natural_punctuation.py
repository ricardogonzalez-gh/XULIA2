"""La puntuación que se oye: puntos, comas e interrogaciones de quien dicta hablando con naturalidad, sin decirlas.

El modelo del equipo puntúa por la entonación, pero no se le puede creer tal cual: en cada pausa pone un punto, también a
mitad de una frase, y en un texto seguido casi todos los puntos se le vuelven comas. Lo que sí hace bien, y es lo que se
aprovecha aquí:
  - oído el final de una frase junto con el comienzo de la siguiente, distingue si la pausa era a mitad de la oración: ahí
    no pone nada. Por eso el punto no se escribe al callarse, sino al empezar la frase siguiente;
  - oída cada oración por separado, distingue la pregunta de la afirmación;
  - con las pausas más largas de lo que fueron, encuentra más finales. Se alargan en el audio, no hay que esperarlas.
Lo que no se oye lo dicen las palabras: la coma de "mas" y de "ou seja", y la exclamación de "que bom", que el modelo no
conoce.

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
LONG_SILENCE = 3.0          # s callado entre dos frases, además de lo que se espera siempre: ya no es buscar una palabra
LONG_SENTENCE = 5           # palabras: con menos, la oración puede no haber hecho más que empezar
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
_ASKS = {"pt": r"(qual|quais|cadê|por que|será que|quanto custa|quantos|quantas|e (você|vocês) o que)\b", "es": r"(cuál|cuáles|por qué|cuánto cuesta|cuántos|cuántas)\b"}
# una exclamación por lo que dice, y solo si no dice nada más
_EXCLAIMS = {"pt": r"parabéns( \S+){0,4}|feliz (natal|aniversário|páscoa|ano novo)( \S+){0,4}|boas festas( \S+){0,3}|(muitas )?felicidades?( (também|para|pra|pelo|pela|ao)( \S+){1,5})?|nossa|uau|oba|eba|viva|socorro|"
                   r"que (bom|ótimo|ótima|legal|lindo|linda|maravilha|delícia|alegria|pena|absurdo|vergonha|horror|susto|incrível|boa notícia)( que( \S+){1,5})?",
             "es": r"felicidades( \S+){0,4}|feliz (navidad|cumpleaños|año nuevo)( \S+){0,4}|socorro|qué (bien|bueno|bonito|bonita|maravilla|alegría|pena|"
                   r"vergüenza|horror|susto)( que( \S+){1,5})?"}
# quien empieza así suele empezar otra oración; seguido de un verbo, casi siempre
_STARTS = {"pt": "eu ele ela eles elas você vocês nós isso isto esse essa este esta", "es": "yo él ella ellos ellas usted ustedes nosotros eso esto ese esa este esta"}
_VERBS = {"pt": "é são está estão foi foram era vai vou vamos tem temos acho quero queria gostaria preciso precisamos pode podemos fica ficou",
          "es": "es son está están fue fueron era va voy vamos tiene tenemos creo quiero quería necesito necesitamos puede podemos queda quedó"}
# y tras un silencio largo, cualquiera, salvo lo que solo puede seguir a algo
_GOES_ON = {"pt": "que se como quando onde quem", "es": "que si como cuando donde quien"}
_OPENS_ANOTHER = {"pt": r"na minha opinião|na verdade|por outro lado|em resumo|por fim|de qualquer forma", "es": r"en mi opinión|en realidad|por otro lado|en resumen|por último"}
_ALWAYS_STARTS = {"pt": r"será que|cadê", "es": r"será que"}
_UNFINISHED = {"pt": "se quando embora como enquanto caso", "es": "si cuando aunque como mientras"}      # "quando cheguei" pide algo más

# (lo que lleva coma delante, palabras que tiene que haber antes)
_COMMA_BEFORE = {"pt": ((r"mas|porém|contudo|todavia|entretanto|no entanto|ou seja|ou melhor", 2), (r"por exemplo|aliás", 1), (r"inclusive|principalmente", 4)),
                 "es": ((r"pero|sin embargo|o sea|mejor dicho", 2), (r"por ejemplo", 1))}
_NO_COMMA_AFTER = {"pt": "e é são era foi está estão nem ou mas um que muito mais como tipo igual pior",
                   "es": "y e es son era fue está están ni o pero un que muy más como igual peor"}
# y detrás: siempre, o si empieza la oración
_COMMA_BEHIND = {"pt": r"ou seja|ou melhor|por exemplo|aliás", "es": r"o sea|mejor dicho|por ejemplo"}
_OPENING = {"pt": r"além disso|no entanto|entretanto|mesmo assim|ainda assim", "es": r"además|sin embargo|aun así"}
_NOT_THAT = {"pt": r"ou seja (?:o que|quem|qual|quando|como|onde|lá)\b|ou melhor (?:que|do que|ainda)\b|além disso (?:que|tudo|aí)\b", "es": r"o sea (?:lo que|quien|cual)\b"}
# tras una pausa, estas también
_AFTER_A_PAUSE = {"pt": r"mas|porém|contudo|todavia|entretanto|no entanto|ou seja|ou melhor|por exemplo|aliás|inclusive|principalmente|especialmente|sobretudo|"
                        r"só que|então|porque|pois",
                  "es": r"pero|sin embargo|o sea|mejor dicho|por ejemplo|sobre todo|especialmente|entonces|porque|pues"}
_ASIDE = {"pt": r"quero dizer|quer dizer|ou seja|ou melhor|aliás|por exemplo", "es": r"quiero decir|o sea|mejor dicho|por ejemplo"}


def with_commas(text, language):
    """Las comas que piden las propias palabras: "chegou mas saiu" -> "chegou, mas saiu". Donde ya hay un signo, no toca nada."""
    language = language[:2]
    if language not in _COMMA_BEFORE:
        return text
    never, no_comma = re.compile(_NOT_THAT[language], re.I), _NO_COMMA_AFTER[language].split()

    def before(needed):
        def comma(found):
            sentence = re.split(r"[.?!,]", text_now[:found.start()])[-1].split()
            alternative = found.group(1).lower() == "ou seja" and re.search(r"\bseja\b", text_now[:found.start()], re.I)
            if len(sentence) < needed or sentence[-1].lower() in no_comma or alternative or never.match(text_now, found.start(1)):
                return found.group()
            return ", " + found.group(1)
        return comma
    for pattern, needed in _COMMA_BEFORE[language]:
        text_now = text
        text = re.sub(rf"(?<=\w) ({pattern})\b", before(needed), text, flags=re.I)
    text_now = text
    return re.sub(rf"(?:(?:(?<=^)|(?<=[.?!,] ))(?:{_COMMA_BEHIND[language]})|(?:(?<=^)|(?<=[.?!] ))(?:{_OPENING[language]}))\b(?= \w)",
                  lambda found: found.group() + ("" if never.match(text_now, found.start()) else ","), text, flags=re.I)


class Heard:
    """Una frase dictada. `end`: el signo que se oyó al final (".", "?" o "!", "" si quedó a medias). `joint`: el que toca entre
    la frase anterior (`previous`) y esta; None si no se sabe. `tail`: el audio con el que se comparará la siguiente. `at`: cuándo acabó."""
    def __init__(self, text, end="", joint=None, tail=None, previous=None, at=0.0):
        self.text, self.end, self.joint, self.tail, self.previous, self.at = text, end, joint, tail, previous, at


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
        self.at = time.monotonic()


class NaturalPunctuation:
    def __init__(self, hear, language, detector):
        """`hear(muestras)` -> resultado de sherpa-onnx; `detector`: el de Silero, para encontrar las pausas."""
        self._hear, self._detector = hear, detector
        self._at_once = ThreadPoolExecutor(3, "puntuacion")
        self._one_by_one = threading.Lock()     # el detector tiene memoria
        self._joins = set(_JOINS.get(language[:2], "").split())
        self._not_last = set(_NOT_LAST.get(language[:2], "").split())
        self._opens = set(_OPENS.get(language[:2], "").split())
        self._starts, self._verbs, self._goes_on, self._unfinished = (
            set(table.get(language[:2], "").split()) for table in (_STARTS, _VERBS, _GOES_ON, _UNFINISHED))
        self._language, self._or = language, {"pt": "ou", "es": "o"}.get(language[:2])
        self._asks, self._exclaims, self._after_a_pause, self._aside, self._always_starts, self._opens_another = (
            re.compile(rf"(?:{table.get(language[:2], '(?!)')})", re.I)
            for table in (_ASKS, _EXCLAIMS, _AFTER_A_PAUSE, _ASIDE, _ALWAYS_STARTS, _OPENS_ANOTHER))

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

    def _sentence_so_far(self, heard):
        """Las palabras de la oración que `heard` deja sin terminar, aunque empezara varias frases antes."""
        words = []
        while heard is not None:
            pieces = re.split(r"[.?!]", heard.text)
            words = pieces[-1].split() + words
            if len(pieces) > 1 or heard.joint not in ("", ","):
                break
            heard = heard.previous
        return words

    def _joint_by_words(self, previous, text, silence, heard=""):
        """Tras una pausa en la que solo se oyó `heard` (nada, o una coma), el signo que piden las palabras."""
        said = self._sentence_so_far(previous)
        new = [_bare(word) for word in text.split()] + [""]
        last, first = _bare(said[-1]) if said else "", new[0]
        if not last or last in self._not_last:
            return heard
        if self._always_starts.match(text) or self._exclaims.fullmatch(" ".join(new[:-1])) or (previous.end == "!" and first in self._starts):
            return "."
        if heard:
            return heard
        if re.match(rf"(?:{self._after_a_pause.pattern})\b", text, re.I):
            return ","
        if self._aside.fullmatch(" ".join(map(_bare, said))) and first not in self._not_last and first not in ("é", "es"):
            return ","
        if len(said) < LONG_SENTENCE or _bare(said[0]) in self._unfinished:
            return ""
        another = first not in self._joins | self._goes_on or self._opens_another.match(text)
        return "." if (silence >= LONG_SILENCE and another) or (first in self._starts and new[1] in self._verbs) else ""

    def warm_up(self):
        """La primera vez tarda el doble: que no sea con lo que se dicta."""
        silence = numpy.zeros(int(TAIL * RATE), numpy.int16)
        for hearing in [self._at_once.submit(self._hear, silence) for _ in range(3)]:
            hearing.result()
        self.pauses(silence)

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
            sentence = " ".join(map(_bare, words[first:last]))
            if self._asks.match(sentence) or (not place and asked):
                words[last - 1].mark = "?"
            elif self._exclaims.fullmatch(sentence):
                words[last - 1].mark = "!"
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
        text = " ".join(map(str, words))
        if joint in ("", ","):      # "um teste (pausa) ou melhor, dois": suena igual que "o melhor"
            text = re.sub(r"^o(?= melhor,)", "ou", text, flags=re.I)
        text = re.sub(r"(?<=, )o(?= melhor,)", "ou", text)
        text = with_commas(text, self._language)
        if joint in ("", ","):
            joint = self._joint_by_words(previous, text, listening.at - len(samples) / RATE - previous.at, joint)
        if joint == "." and previous.end in ("?", "!"):
            joint = previous.end
        if joint == "?" and not sentences and _bare(words[0]) == self._or and len(words) >= SHORTEST_SENTENCE:
            end = "?"       # "está quente? Ou está frio?"
        return Heard(text, "." if end == "," else end, joint, samples[-int(TAIL * RATE):], previous, listening.at)
