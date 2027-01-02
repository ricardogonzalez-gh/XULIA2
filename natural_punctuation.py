"""Los puntos, las comas y las interrogaciones de quien dicta hablando con naturalidad, sin decirlos.

El modelo que reconoce la voz ya puntúa, pero solo por la entonación: en cada pausa pone un punto, también a mitad de una
frase. Aquí decide otro, que lee las palabras (un BERT entrenado para puntuar textos), y lo que opina se junta con lo que
se oyó: cuánto duró la pausa y qué signo puso el primero. Cuánto pesa cada cosa no está escrito a mano: se ajustó con
muchas voces y frases, y viene con el modelo.

El signo entre dos frases se decide al empezar la segunda, cuando ya se sabe cómo sigue. La interrogación se pone al
momento, y si lo que sigue la desmiente, se cambia.

El modelo se busca en `puntuacion`, dentro de la carpeta del que reconoce la voz:
  model.onnx   el BERT: de las palabras en minúscula y sin signos, la probabilidad de cada signo tras cada una
  vocab.txt    sus trozos de palabra
  pesos.json   {"signs": el signo de cada salida, "between": los pesos entre dos palabras, "last": los de la última}
Sin él, los signos hay que decirlos. Todo se hace en memoria: aquí no se guarda ni se envía nada.
"""
import json
import os
import re

import numpy

RATE = 16000
SHORTEST_PAUSE = 0.12       # s: menos es la oclusión de una consonante
LONG_PAUSE = 0.45           # s
VOICE = 0.3
CONTEXT = 60                # palabras de antes que se leen con la frase nueva
SIGNS = ("", ",", ".", "?")     # lo que se decide, en el orden de los pesos
SURE = 0.5                  # para poner la interrogación sin esperar a lo que sigue

# el modelo casi nunca pone "!": una exclamación por lo que dice, y solo si no dice nada más
_EXCLAIMS = {"pt": r"parabéns( \S+){0,4}|feliz (natal|aniversário|páscoa|ano novo)( \S+){0,4}|boas festas( \S+){0,3}|(muitas )?felicidades?( (também|para|pra|pelo|pela|ao)( \S+){1,5})?|nossa|uau|oba|eba|viva|socorro|"
                   r"que (bom|ótimo|ótima|legal|lindo|linda|maravilha|delícia|alegria|pena|absurdo|vergonha|horror|susto|incrível|boa notícia)( que( \S+){1,5})?",
             "es": r"felicidades( \S+){0,4}|feliz (navidad|cumpleaños|año nuevo)( \S+){0,4}|socorro|qué (bien|bueno|bonito|bonita|maravilla|alegría|pena|"
                   r"vergüenza|horror|susto)( que( \S+){1,5})?"}


class Heard:
    """Una frase dictada. `end`: el signo con el que acaba si no sigue nada más ("" si quedó a medias). `joint`: el que toca
    entre la frase anterior (`previous`) y esta; None si no hay anterior. `mark`: el que puso al final el que reconoce la voz.
    `words`: las últimas palabras, para leerlas con la frase siguiente."""
    def __init__(self, text, end="", joint=None, previous=None, mark="", words=()):
        self.text, self.end, self.joint, self.previous, self.mark, self.words = text, end, joint, previous, mark, list(words)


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


def pieces(words, wanted, seconds, around=3):
    """[(de, hasta)], en segundos, de lo grabado: donde están esas palabras, con tres a cada lado. Preguntar por ahí tarda mucho
    menos que por la frase entera. Vacío si no compensa o no se encuentran."""
    wanted, found = {_bare(word) for word in wanted}, []
    places = [place for place, word in enumerate(words) if _bare(word.text) in wanted]
    if not wanted <= {_bare(words[place].text) for place in places}:
        return []
    for place in places:
        first, last = max(0, place - around), min(len(words), place + around + 1)
        if found and first <= found[-1][1]:
            found[-1][1] = last
        else:
            found.append([first, last])
    found = [(max(0.0, words[first].start - 0.2) if first else 0.0, words[last].start if last < len(words) else seconds) for first, last in found]
    # se pregunta por todos a la vez: lo que se tarda es lo que tarde el más largo
    return found if found and len(found) <= 3 and max(end - start for start, end in found) < 0.7 * seconds else []


class TextModel:
    """El que lee las palabras."""

    def __init__(self, folder):
        import onnxruntime
        with open(os.path.join(folder, "vocab.txt"), encoding="utf-8") as file:
            self._number = {piece.rstrip("\n"): number for number, piece in enumerate(file)}
        with open(os.path.join(folder, "pesos.json"), encoding="utf-8") as file:
            weights = json.load(file)
        self.between, self.last = numpy.array(weights["between"]), numpy.array(weights["last"])
        # "!" cuenta como punto
        self._groups = [[at for at, sign in enumerate(weights["signs"]) if sign and sign in group] for group in (",", ".!", "?")]
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.enable_cpu_mem_arena = 2, False
        self._session = onnxruntime.InferenceSession(os.path.join(folder, "model.onnx"), options, providers=["CPUExecutionProvider"])

    def _pieces(self, word):
        """Los trozos del vocabulario que forman la palabra, siempre el más largo que quepa."""
        found = []
        for part in re.findall(r"\w+|[^\w\s]", word):
            at, pieces = 0, []
            while at < len(part):
                size = next((size for size in range(len(part) - at, 0, -1) if ("##" if at else "") + part[at:at + size] in self._number), 0)
                if not size:
                    pieces = ["[UNK]"]
                    break
                pieces.append(("##" if at else "") + part[at:at + size])
                at += size
            found += pieces
        return [self._number[piece] for piece in found]

    def read(self, words):
        """La probabilidad de coma, de punto y de interrogación detrás de cada palabra."""
        pieces, first = [self._number["[CLS]"]], []
        for word in words:
            first.append(len(pieces))
            pieces += self._pieces(word)
        found = self._session.run(None, {"ids": numpy.array([pieces + [self._number["[SEP]"]]], numpy.int64)})[0][0][first]
        return numpy.stack([found[:, group].sum(1) for group in self._groups], 1)


def _probabilities(weights, read, heard):
    """La de cada uno de SIGNS. `read`: lo que opina el que lee, para un sitio; `heard`: lo que se oyó en él."""
    comma, stop, question = read
    least, none = 1e-3, max(1e-3, 1 - sum(read))
    said = [1.0] + [numpy.log((chance + least) / none) for chance in (comma, stop, question, sum(read))]
    scores = numpy.array(said + heard) @ weights
    scores = numpy.exp(scores - scores.max())
    return scores / scores.sum()


def _marks(mark):
    return [float(mark == sign) for sign in SIGNS[1:]]


class NaturalPunctuation:
    def __init__(self, model, detector, language):
        """`model`: un TextModel; `detector`: el de Silero, para encontrar las pausas. Solo se usa desde un hilo a la vez."""
        self._model, self._detector = model, detector
        self._exclaims = re.compile(_EXCLAIMS.get(language[:2], "(?!)"))
        self._misheard = language[:2] == "pt"

    def pauses(self, samples):
        """[(inicio, fin)] en segundos de los silencios que quedan entre dos palabras."""
        size = self._detector.chunk_samples()
        self._detector.reset()
        found, quiet, spoken = [], None, False
        for at in range(0, len(samples) - size + 1, size):
            if self._detector.process_chunk(samples[at:at + size].tobytes()) >= VOICE:
                if quiet is not None and spoken and at - quiet >= SHORTEST_PAUSE * RATE:
                    found.append((quiet / RATE, at / RATE))
                quiet, spoken = None, True
            elif quiet is None:
                quiet = at
        return found

    def warm_up(self):
        """La primera vez tarda más: que no sea con lo que se dicta."""
        self._model.read(["um"] * CONTEXT)

    def _between(self, read, pause=0.0, mark="", phrases=False):
        """El signo entre dos palabras; `phrases`: entre la última de una frase y la primera de la siguiente."""
        inside, across = ([0.0] * 3, _marks(mark)) if phrases else (_marks(mark), [0.0] * 3)
        heard = [numpy.log1p(5 * min(pause, 6)), float(pause > LONG_PAUSE), float(phrases)] + inside + across
        return SIGNS[int(_probabilities(self._model.between, read, heard).argmax())]

    def _end(self, read, mark):
        """El signo de la última palabra, sin saber qué sigue."""
        chances = _probabilities(self._model.last, read, _marks(mark))
        if chances[SIGNS.index("?")] > SURE:
            return "?"
        return "." if SIGNS[int(chances.argmax())] in (".", "?") else ""

    def mark(self, result, data, previous=None):
        """El Heard de una frase. `result`: lo que se reconoció en `data` (16 kHz, 16 bits); `previous`: el Heard de la anterior."""
        words = words_of(result)
        if not words:
            return None
        bare = [_bare(word) or "x" for word in words]
        before = previous.words if previous is not None else []
        read, pauses = self._model.read(before + bare), self.pauses(numpy.frombuffer(data, numpy.int16))
        joint = self._between(read[len(before) - 1], mark=previous.mark, phrases=True) if before else None
        end = self._end(read[-1], words[-1].mark)
        heard = words[-1].mark
        for index, (word, after) in enumerate(zip(words, words[1:])):
            pause = next((until - at for at, until in pauses if word.start < (at + until) / 2 <= after.start + 0.1), 0.0)
            word.mark = self._between(read[len(before) + index], pause, word.mark)
        words[-1].mark = end
        first = 0
        for index, word in enumerate(words):
            if word.mark in (".", "?") or index == len(words) - 1:
                whole = first or joint not in ("", ",")
                if whole and self._exclaims.fullmatch(" ".join(bare[first:index + 1])):
                    word.mark = "!"
                first = index + 1
                if first < len(words):
                    words[first].text = words[first].text[0].upper() + words[first].text[1:]
        if joint and previous.end == "!" and joint != ",":
            joint = "!"
        end, words[-1].mark = words[-1].mark, ""
        text = " ".join(map(str, words))
        if self._misheard:      # suenan igual, y entre comas casi siempre es la segunda
            text = re.sub(r"(?<=, )o(?= melhor,)" + (r"|^o(?= melhor,)" if joint in ("", ",") else ""), "ou", text, flags=re.I)
        return Heard(text, end, joint, previous, heard, (before + bare)[-CONTEXT:])
