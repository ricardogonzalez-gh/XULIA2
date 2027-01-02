"""Las frases que son órdenes, sacadas de las reglas de patterns.<idioma>.txt, y a cuál suena lo que se oyó.

El reconocedor escribe a veces otra cosa que suena casi igual: "fechar grátis" por "fechar grade". Aquí se compara el
sonido, no las letras. Una orden cara de equivocar (cerrar, borrar, apagar) nunca sale por parecido.
"""
import re
import unicodedata

try:
    import re._parser as sre_parse
except ImportError:
    import sre_parse

PER_RULE = 400      # frases como mucho de una regla: hay reglas con muchas combinaciones de números
LIMIT, GAP = 0.25, 0.08     # distancia máxima, y cuánto más lejos tiene que estar la segunda orden
MIN_SOUND = 4       # con menos sonidos ("sair", "ok") casi todo se parece
ONE_WORD_LIMIT = 0.12       # una palabra suelta se parece por casualidad: "silêncio", "silenciar"

COSTLY = re.compile(r"cerrar_(?:ventana|aplicacion|solapa)|salir_xulia|(?:de)?activate|pause|silenciar_sonido|cortar|borrar\w*|suprimir\w*"
                    r"|backspace|delete|correct_\w+|ejecutar_\w+|dictation_\w+")


def _strings(tree, limit):
    """Los textos que casan con una expresión regular ya analizada, sin repeticiones ni dígitos."""
    results = [""]
    for kind, value in tree:
        kind = str(kind)
        if kind in ("AT", "ASSERT", "ASSERT_NOT"):
            continue
        if kind == "LITERAL":
            options = [chr(value)]
        elif kind == "IN":
            options = [chr(item[1]) for item in value if str(item[0]) == "LITERAL"] or (
                [" "] if "CATEGORY_SPACE" in str(value) else [])
        elif kind == "BRANCH":
            options = [text for branch in value[1] for text in _strings(branch, limit)]
        elif kind == "SUBPATTERN":
            options = _strings(value[3], limit)
        elif kind in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            low, _, inside = value
            once = _strings(inside, limit)
            options = ([""] if low == 0 else []) + [text * max(low, 1) for text in once]
        else:
            options = []        # "." y lo que no se puede decir de antemano
        results = [start + option for start in results for option in options][:limit * 4]
        if not results:
            return []
    return results


def _plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def phrases_of(pattern):
    """Las frases que acepta la regla. "bot[oõ]es" da solo "botões": quien la lee en voz alta necesita las tildes."""
    found = {}
    for text in _strings(sre_parse.parse(pattern.pattern, pattern.flags & ~re.UNICODE), PER_RULE):
        text = " ".join(text.lower().split())
        if text and pattern.fullmatch(text):
            plain = _plain(text)
            if len(text.encode("utf-8")) > len(found.get(plain, "").encode("utf-8")):
                found[plain] = text
    return list(found.values())[:PER_RULE]


_COMMON = (("ch", "x"), ("qu(?=[ei])", "k"), ("gu(?=[ei])", "g"), ("g(?=[ei])", "j"), ("c(?=[eiy])", "s"), ("[cq]", "k"), ("ph", "f"),
           ("h", ""), ("y", "i"), ("z", "s"), ("w", "u"))
_SOUNDS = {"pt": (("lh", "li"), ("nh", "ni")) + _COMMON + (("ou\\b", "u"), ("l\\b", "u"), ("m\\b", "n"), ("o\\b", "u"), ("e\\b", "i"), ("x", "s")),
           "es": (("ll", "i"), ("ñ", "ni")) + _COMMON + (("v", "b"), ("x", "s"))}


def sound(text, language="pt"):
    """Cómo suena, escrito con pocas letras: "seleção" y "selessao" son lo mismo."""
    text = _plain(text.lower().replace("ç", "s").replace("ñ", "ni"))
    text = " ".join(re.sub(r"[^a-z0-9 ]", " ", text).split())
    for old, new in _SOUNDS.get(language[:2], _COMMON):
        text = re.sub(old, new, text)
    return re.sub(r"(.)\1", r"\1", text)


def distance(one, other):
    """0 si suenan igual, 1 si no se parecen. Cambiar una vocal por otra cuenta la mitad."""
    if not one or not other:
        return 1.0
    row = list(range(len(other) + 1))
    for i, a in enumerate(one, 1):
        new = [i]
        for j, b in enumerate(other, 1):
            change = 0 if a == b else 0.5 if a in "aeiou" and b in "aeiou" else 1
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + change))
        row = new
    return row[-1] / max(len(one), len(other))


class Vocabulary:
    def __init__(self, rules, language):
        """`rules`: {clave: expresión}, por orden: si dos reglas aceptan la frase, es de la primera."""
        self.language = language
        self.key = {}           # frase -> clave
        for key, pattern in rules.items():
            for phrase in phrases_of(pattern):
                self.key.setdefault(phrase, key)
        self._sounds = [(sound(phrase, language), phrase) for phrase in self.key]
        # sin las que suenan igual ("colar seleção", "colarselecão"): para una lista cerrada son dudas de más
        self.distinct = list({(self.key[phrase], heard.replace(" ", "")): phrase for heard, phrase in reversed(self._sounds)
                              if not re.search(r"\d", phrase)}.values())[::-1]
        self._plain_key = {_plain(phrase): key for phrase, key in reversed(self.key.items())}
        starts = {" ".join(phrase.split()[:size]) for phrase in self._plain_key for size in range(1, len(phrase.split()))}
        self._starts = starts & set(self._plain_key)

    def may_go_on(self, phrase):
        """¿Es el comienzo de otra orden? ("apagar", de "apagar palavra")"""
        return _plain(" ".join(phrase.lower().split())) in self._starts

    def costly(self, phrase):
        return bool(COSTLY.fullmatch(self._plain_key.get(_plain(phrase), "")))

    def alike(self, one, other):
        return distance(sound(one, self.language), sound(other, self.language))

    def nearest(self, text):
        """(distancia, frase) de la que más se parece, por lejos que esté."""
        heard = sound(text, self.language)
        return min((distance(heard, candidate), phrase) for candidate, phrase in self._sounds)

    def closest(self, text):
        """La orden a la que suena `text`, o None si ninguna está cerca, si hay dos parecidas o si es cara de equivocar."""
        heard = sound(text, self.language)
        if len(heard) < MIN_SOUND:
            return None
        limit = LIMIT if " " in heard else ONE_WORD_LIMIT
        best = {}       # clave -> (distancia, frase)
        for candidate, phrase in self._sounds:
            longest = max(len(candidate), len(heard))
            if abs(len(candidate) - len(heard)) <= (limit + GAP) * longest:
                found = distance(heard, candidate), phrase
                key = self.key[phrase]
                if key not in best or found < best[key]:
                    best[key] = found
        order = sorted(best.values())
        if not order or order[0][0] > limit or (len(order) > 1 and order[1][0] - order[0][0] < GAP):
            return None
        return None if self.costly(order[0][1]) else order[0][1]
